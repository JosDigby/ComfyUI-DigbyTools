# Written by Claude 2026-12-03

import torch
from typing_extensions import override

from comfy_api.latest import ComfyExtension, io


class DigbySwapImageLeftRight(io.ComfyNode):
    """Swaps the left and right halves of an image (or batch of images).

    ComfyUI images are tensors shaped [batch, height, width, channels],
    so the width axis is dim=2.
    """

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="DigbySwapImageHalves",
            display_name="Digby Swap Image (Left/Right)",
            category="DigbyTools/image",
            inputs=[
                io.Image.Input("image"),
            ],
            outputs=[
                io.Image.Output(),
            ],
        )

    @classmethod
    def execute(cls, image: torch.Tensor) -> io.NodeOutput:
        width = image.shape[2]
        mid = width // 2

        left = image[:, :, :mid, :]
        right = image[:, :, mid:, :]

        # Output width is unchanged, even for odd widths.
        swapped = torch.cat((right, left), dim=2)
        return io.NodeOutput(swapped)

