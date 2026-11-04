from __future__ import annotations
from comfy_api.latest import io

import math

class DigbyH3ResolutionPicker(io.ComfyNode):
    @classmethod
    
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="DigbyH3ResolutionPicker",
            display_name="Digby H3 Resolution Picker",
            category="DigbyTools",
            inputs=[               
                io.Combo.Input("aspect_ratio", default="16:9 Widescreen", options=("1:1 Square", "3:2 Photo", "16:9 Widescreen", "1.85:1 Cinema")),
                io.Combo.Input("orientation", default="landscape", options=("portrait", "landscape")),
                io.Int.Input(id="short_length", default=768, min=32, max=1024, step=32),
                io.Float.Input(id="seconds", default=5.0, min=1.0, max=60.0, step=0.1),
                io.Float.Input(id="target_megapixels", default=0, min=0, max=1, step=0.01),
                io.Image.Input(id="source_shape", optional=True)
            ],
            outputs=[
                io.Int.Output(display_name="width"),
                io.Int.Output(display_name="height"),
                io.Int.Output(display_name="frame_count"),
                io.Int.Output(display_name="target_width"),
                io.Int.Output(display_name="target_height")
            ]
        )
    
    @classmethod
    def execute(cls, aspect_ratio, orientation, short_length, seconds, target_megapixels, source_shape=None):
        long_length_multiplier = 1.0      
        nearest = 32
        short_latent_length = math.floor(short_length / nearest)
        match aspect_ratio:
            case "1:1 Square": long_length_multiplier = 1.0
            case "3:2 Photo": long_length_multiplier = 3.0/2.0
            case "16:9 Widescreen": long_length_multiplier = 16.0/9.0
            case "1.85:1 Cinema" : long_length_multiplier = 1.85

        if (source_shape is not None):
            [B,H,W,C] = source_shape.shape
            if (H/W < 1):
                long_length_multiplier = W/H
                orientation="landscape"
            else:
                long_length_multiplier = H/W
                orientation="portrait"

        long_latent_length = math.floor(short_latent_length * long_length_multiplier)

        width=nearest
        height=nearest

        match orientation:
            case "portrait":
                width = short_latent_length * nearest
                height = long_latent_length * nearest
            case "landscape":
                width = long_latent_length * nearest
                height = short_latent_length * nearest

        frame_count = int((math.floor((seconds * 24) / 17) * 17) + 5)

        upscale_factor = 1.0
        start_megapixels = (width*height)/(1024.0*1024.0)
        if (target_megapixels > start_megapixels):
            upscale_factor = math.sqrt( target_megapixels / start_megapixels)

        return io.NodeOutput(width, height, frame_count, math.floor(width*upscale_factor), math.floor(height*upscale_factor))
    