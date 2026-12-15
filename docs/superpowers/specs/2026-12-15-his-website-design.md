# HIS website on miniodoo: theme, header, footer, home page

Date: 2026-12-15. Status: decided by the lead engineer (the Director asked for no
prompts and delegated the choices; each one is listed below so it can be reversed).

## Problem

The public Odoo website (https://miniodoo.his.edu.dz) still shows Odoo's default
theme and placeholders: "Your Logo", "+1 555-555-5556",
"info@yourcompany.example.com", "We are a team of passionate people…",
"Copyright © Company name", a purple palette and Google-hosted Inter fonts. It
serves the teaching job offers (`/jobs`), the academic application form and the
teacher portal (`/my/teaching`).

## Decisions

1. **Role of the site: careers and teacher space**, with a clear link to the main
   site his.edu.dz. Not a second copy of his.edu.dz.
2. **Languages:** the three active website languages (fr, en, ar). Every new term
   in `i18n/fr.po` and `i18n/ar.po`. Odoo renders Arabic right to left. The
   website default language is NOT changed (links already sent by e-mail keep
   working).
3. **Company record untouched.** The official public facts (address, phones,
   accreditation, social links) live in the module's templates, translatable,
   taken only from his.edu.dz as read on 2026-12-14. No e-mail is shown (the
   official address is not known: ask the Director).
4. **Logo:** the repo's white HIS logo (`his_theme/static/img/his_logo_white.png`)
   on the navy header. The official vector logo is an open item for the Director.
5. **Theme the supported way:** a website colour palette `his` (o-color-1 navy
   `#003874`, o-color-5 dark navy, light navy greys; teal only as an accent line,
   never text), header colour combination 4 (navy), footer 5 (dark navy), the HIS
   font (Figtree + Readex Pro for Arabic, shipped by `his_theme`, no Google
   Fonts request), radius 0 on buttons and inputs. Set through
   `$o-color-palettes` and `$o-website-values-palettes` in
   `web._assets_primary_variables`, like an Odoo theme module. No `!important`.
6. **Header:** logo, menu Home / Jobs / Teacher space / Contact us, the main phone,
   language switch, sign in, and the call to action "HIS University" opening
   https://www.his.edu.dz in a new tab (replaces "Contact Us").
7. **Home page** (inherits `website.homepage`, also copied by Odoo onto the
   website-specific copy): hero photo + "Teach at HIS" with buttons to the offers
   and the teacher space; key facts (founded 2019, accreditation no. 1951 of
   26 November 2019, 6,500 m² campus, LMD); the four faculties; the five values;
   a closing band "Take the first step towards academic excellence".
8. **Footer:** about HIS + accreditation, useful links, contact (address, three
   phones), the six social networks, "© HIS University". "Powered by Odoo"
   removed. Contact page: the "My Company / 3575 Fake Buena Vista" block replaced
   by the HIS address and phones.
9. **Website name** "HIS University" and logo set on the default website at
   install.
10. **Performance:** hero as a 1600 px WebP (< 120 KB), no external font, the
    logo reused from `his_theme`.

## Out of scope

Programmes per faculty (the FR and EN lists of his.edu.dz differ: ask the
Director), an e-mail address, the official vector logo, a news/blog section,
production (not touched).

## Module

`his_website` (depends `website`, `website_hr_recruitment`, `portal`, `his_theme`),
added to CI `MODULES`. Test: the home, contact and jobs pages render with HIS
content and without any Odoo placeholder, in fr and ar (`dir="rtl"`).

## Verification

Render on staging, desktop and mobile, fr and ar: home, /jobs, a job page, the
application form, /my/teaching (portal teacher). Measure the first load from
outside.
