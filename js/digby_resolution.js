import { app } from "../../scripts/app.js";

const NODE_CLASS = "DigbyH3ResolutionPicker";
const MARGIN = 28;   // pixels reserved at the bottom of the node for the readout
const PADDING = 9;   // gap between the text baseline and the node's bottom edge

app.registerExtension({
    name: "DigbyH3ResolutionPicker",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_CLASS) return;

        // --- reserve space at the bottom of the node -------------------------
        const computeSize = nodeType.prototype.computeSize;
        nodeType.prototype.computeSize = function () {
            const size = computeSize.apply(this, arguments);
            size[1] += MARGIN;
            return size;
        };

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = onNodeCreated?.apply(this, arguments);
            this.executedResult = null;      // last value returned by the backend
            this.setSize(this.computeSize());
            return r;
        };

        const onConnectionsChange = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function (side,slot,connect,link_info,slot_info) {
    		const r = onConnectionsChange?.apply(this, arguments);   
            if ((side == 1) && (slot_info.name == "source_shape")) {
                var link_active = ((link_info != null) && (connect)) 
                    this.widgets[0].disabled = link_active
                    this.widgets[1].disabled = link_active
            }
        };


        // --- work out what to show ------------------------------------------
        // Read the widget at draw time so the readout tracks the input live,
        // with no callback wiring needed. ComfyUI marks the canvas dirty on any
        // widget change, so this redraws on every edit or drag.
        nodeType.prototype.getLiveResult = function (widget_name) {
            const input = this.inputs?.find((i) => i.name === widget_name);
            if (input && input.link != null) {
                // "x" is driven by a link, so the frontend can't know the value
                // until the graph runs. Fall back to the executed result.
                return this.executedResult ?? null;
            }

            const widget = this.widgets?.find((w) => w.name === widget_name);
            if (!widget) return this.executedResult ?? null;

            return widget.value;
        };

        // --- draw it in the reserved strip -----------------------------------
        const onDrawForeground = nodeType.prototype.onDrawForeground;
        nodeType.prototype.onDrawForeground = function (ctx) {
            onDrawForeground?.apply(this, arguments);
            if (this.flags?.collapsed) return;

            const short_length = this.getLiveResult("short_length");
            const aspect_ratio = this.getLiveResult("aspect_ratio");
            const orientation = this.getLiveResult("orientation");

            var long_multiplier = 1.0
            switch (aspect_ratio.substring(0,3))
            {
                case "1:1":
                    long_multiplier = 1.0
                    break
                case "3:2":
                    long_multiplier = 1.5
                    break
                case "16:":
                    long_multiplier = 1.777778
                    break
                case "1.8":
                    long_multiplier = 1.85
                    break
            }

            const long_length = Math.floor(short_length * long_multiplier / 32) * 32

            var width = long_length
            var height = short_length

            const megapixels = (width*height)/(1024*1024)

            if (orientation === "portrait") {
                height = long_length
                width = short_length
            }

            const text = `${width} x ${height} (${megapixels.toFixed(2)}mp)`

            const y = this.size[1] - PADDING;

            ctx.save();

            // subtle divider above the readout
            ctx.strokeStyle = "rgba(255,255,255,0.12)";
            ctx.beginPath();
            ctx.moveTo(8, this.size[1] - MARGIN + 4);
            ctx.lineTo(this.size[0] - 8, this.size[1] - MARGIN + 4);
            ctx.stroke();

            ctx.font = "12px monospace";
            ctx.textAlign = "center";
            ctx.textBaseline = "alphabetic";
            ctx.fillStyle = short_length === null ? "#888" : "#d7ecff";
            ctx.fillText(text, this.size[0] * 0.5, y);

            ctx.restore();
        };

        // --- keep the linked-input case honest -------------------------------
        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            onExecuted?.apply(this, arguments);
            const v = message?.result?.[0];
            if (v !== undefined) {
                this.executedResult = Number(v);
                this.setDirtyCanvas(true, false);
            }
        };

        // don't let the node be shrunk into the readout
        const onResize = nodeType.prototype.onResize;
        nodeType.prototype.onResize = function (size) {
            const min = this.computeSize();
            size[1] = Math.max(size[1], min[1]);
            onResize?.apply(this, arguments);
        };
    },
});