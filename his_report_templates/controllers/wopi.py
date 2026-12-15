"""The three WOPI calls Collabora needs to edit a template draft: CheckFileInfo, GetFile, PutFile.

Every call is checked again (signed token, user still a designer) and touches the draft only,
never the template in use.
"""

import base64
import logging
import re

from odoo.exceptions import UserError
from odoo.http import Controller, request, route

from ..wizards.his_template_upload import MAX_SIZE

ODT = "application/vnd.oasis.opendocument.text"
TOKEN_RE = re.compile(r"(access_token=)[^&\s\"]+")


class HideWopiToken(logging.Filter):
    """WOPI sends the token in the query string: keep it out of the access log."""

    def filter(self, record):
        message = record.getMessage()
        if "/his/wopi/" in message:
            record.msg, record.args = TOKEN_RE.sub(r"\1***", message), None
        return True


logging.getLogger("werkzeug").addFilter(HideWopiToken())


def _timestamp(draft):
    return draft.write_date.isoformat(timespec="microseconds") + "Z"


class TemplateWopi(Controller):
    def _draft(self, draft_id, token):
        """(draft, None) or (None, refusal)."""
        draft = request.env["his.template.draft"]._his_from_token(draft_id, token)
        if draft is None:
            return None, request.make_response("", status=401)
        if not draft:
            return None, request.make_response("", status=404)
        return draft, None

    @route("/his/wopi/files/<int:draft_id>", type="http", auth="public", methods=["GET"], save_session=False)
    def check_file_info(self, draft_id, access_token=None, **kwargs):
        draft, refusal = self._draft(draft_id, access_token)
        if refusal:
            return refusal
        user = draft.env.user
        return request.make_json_response(
            {
                "BaseFileName": f"{draft.report_id.name}.odt",
                "Size": len(base64.b64decode(draft.file)),
                "OwnerId": str(draft.create_uid.id),
                "UserId": str(user.id),
                "UserFriendlyName": user.name,
                "UserCanWrite": True,
                "UserCanNotWriteRelative": True,
                "SupportsLocks": False,
                "PostMessageOrigin": draft.get_base_url(),
                "LastModifiedTime": _timestamp(draft),
            }
        )

    @route("/his/wopi/files/<int:draft_id>/contents", type="http", auth="public", methods=["GET"], save_session=False)
    def get_file(self, draft_id, access_token=None, **kwargs):
        draft, refusal = self._draft(draft_id, access_token)
        if refusal:
            return refusal
        return request.make_response(base64.b64decode(draft.file), headers=[("Content-Type", ODT)])

    @route(
        "/his/wopi/files/<int:draft_id>/contents",
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
        save_session=False,
    )
    def put_file(self, draft_id, access_token=None, **kwargs):
        draft, refusal = self._draft(draft_id, access_token)
        if refusal:
            return refusal
        if (request.httprequest.content_length or 0) > MAX_SIZE:
            return request.make_response("", status=413)
        try:
            draft._his_save(request.httprequest.get_data())
        except UserError:
            return request.make_response("", status=400)
        return request.make_json_response({"LastModifiedTime": _timestamp(draft)})
