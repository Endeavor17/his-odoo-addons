import { Component } from "@odoo/owl";

export class MascotRing extends Component {
    static template = "his_mascot.Ring";
    static props = {
        size: Number,
        bold: { type: Boolean, optional: true },
        mood: { type: String, optional: true },
        angle: { type: Number, optional: true },
    };

    get style() {
        const angle = this.props.mood === "pointing" ? `--his-mascot-point: ${this.props.angle ?? 180}deg;` : "";
        return `--his-mascot-s: ${this.props.size}px; ${angle}`;
    }

    get className() {
        const mood = this.props.mood || "idle";
        return {
            o_his_mascot_bold: Boolean(this.props.bold),
            [`o_his_mascot_${mood}`]: mood !== "idle",
        };
    }
}
