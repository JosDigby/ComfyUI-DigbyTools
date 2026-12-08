from typing_extensions import override

import torch
from comfy_api.latest import ComfyExtension, io

T_DIM = 2  # temporal dimension of video latents: [B, C, T, H, W]


def _copy_frames(target, source, start, src_start, n):
    chunk = source[:, :, src_start:src_start + n].to(device=target.device, dtype=target.dtype)
    if chunk.shape[0] == 1 and target.shape[0] > 1:
        chunk = chunk.expand(target.shape[0], -1, -1, -1, -1)
    target[:, :, start:start + n] = chunk


class DigbyLatentOverwriteFrames(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="DigbyLatentOverwriteFrames",
            display_name="Digby Latent Overwrite Frames",
            category="DigbyTools",
            description=(
                "Copies latent frames from latentSrc into latentDest, starting at "
                "the given latent frame index. Negative indices count from the end "
                "of latentDest. Optionally generates a noise_mask that locks the "
                "overwritten frames."
            ),
            inputs=[
                io.Latent.Input("latentDest", tooltip="Latent that receives the frames."),
                io.Latent.Input("latentSrc", tooltip="Latent whose frames are copied in."),
                io.Int.Input(
                    "latent_frame_index",
                    default=0,
                    min=-4096,
                    max=4096,
                    step=1,
                    tooltip="Latent-frame offset in latentDest where latentSrc's first frame is written. "
                            "Negative values count from the end.",
                ),
                io.Boolean.Input(
                    "generate_noise_mask",
                    default=False,
                    tooltip="Add a noise_mask to the output: 0.0 over the frames taken from latentSrc "
                            "(preserved), 1.0 elsewhere (denoised). If latentDest already has a "
                            "compatible mask, it is used as the base.",
                ),
            ],
            outputs=[io.Latent.Output()],
        )

    @classmethod
    def execute(cls, latentDest, latentSrc, latent_frame_index, generate_noise_mask) -> io.NodeOutput:
        dest = latentDest["samples"]
        src = latentSrc["samples"]

        if dest.ndim != 5 or src.ndim != 5:
            raise ValueError(
                f"Expected 5D video latents [B, C, T, H, W], got dest {tuple(dest.shape)} "
                f"and src {tuple(src.shape)}."
            )
        if dest.shape[1] != src.shape[1] or dest.shape[3:] != src.shape[3:]:
            raise ValueError(
                f"Channel/spatial mismatch: dest {tuple(dest.shape)} vs src {tuple(src.shape)}."
            )
        if src.shape[0] != dest.shape[0] and src.shape[0] != 1:
            raise ValueError(
                f"Batch mismatch: dest batch {dest.shape[0]}, src batch {src.shape[0]} "
                "(src batch must match or be 1)."
            )

        t_dest, t_src = dest.shape[T_DIM], src.shape[T_DIM]

        # Resolve start position (negative = from end of dest)
        start = latent_frame_index
        if start < 0:
            start += t_dest
        src_start = 0
        if start < 0:  # still before frame 0 -> skip leading src frames
            src_start = -start
            start = 0

        n = min(t_src - src_start, t_dest - start)
        n = max(n, 0)

        out = latentDest.copy()
        new_samples = dest.clone()
        if n > 0:
            _copy_frames(new_samples, src, start, src_start, n)
        out["samples"] = new_samples

        d_mask = latentDest.get("noise_mask")
        s_mask = latentSrc.get("noise_mask")
        d_mask_ok = d_mask is not None and d_mask.ndim == 5 and d_mask.shape[T_DIM] == t_dest
        s_mask_ok = s_mask is not None and s_mask.ndim == 5 and s_mask.shape[T_DIM] == t_src

        if generate_noise_mask:
            # Base: existing dest mask if compatible, otherwise all ones (denoise everywhere)
            if d_mask_ok:
                mask = d_mask.clone().to(dtype=torch.float32)
            else:
                mask = torch.ones(
                    (dest.shape[0], 1, t_dest, dest.shape[3], dest.shape[4]),
                    device=dest.device, dtype=torch.float32,
                )
            # Lock the frames that came from latentSrc
            if n > 0:
                mask[:, :, start:start + n] = 0.0
            out["noise_mask"] = mask
        elif d_mask_ok and s_mask_ok and n > 0:
            # Original behavior: carry src's per-frame mask into dest's mask
            new_mask = d_mask.clone()
            _copy_frames(new_mask, s_mask, start, src_start, n)
            out["noise_mask"] = new_mask

        return io.NodeOutput(out)

