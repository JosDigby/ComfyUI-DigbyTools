from typing_extensions import override

import torch
from comfy_api.latest import ComfyExtension, io
from comfy.nested_tensor import NestedTensor

T_DIM = 2        # temporal dim of the video latent: [B, C, T, H, W]
AUDIO_T_DIM = 3  # temporal dim of the audio latent, e.g. LTXV-style [B, C, T, F]. Change if yours differs.


def _split(x):
    """Return (video_tensor, tuple_of_remaining_tensors, was_nested)."""
    if x is None:
        return None, (), False
    if getattr(x, "is_nested", False):
        parts = x.unbind()
        return parts[0], tuple(parts[1:]), True
    return x, (), False


def _join(video, rest, nested):
    if nested:
        return NestedTensor((video, *rest))
    return video


def _copy_along(target, source, dim, t_start, s_start, length):
    """target[..., t_start:t_start+length, ...] = source[..., s_start:s_start+length, ...] along `dim`."""
    chunk = source.narrow(dim, s_start, length).to(device=target.device, dtype=target.dtype)
    if chunk.shape[0] == 1 and target.shape[0] > 1:
        chunk = chunk.expand(target.shape[0], *chunk.shape[1:])
    target.narrow(dim, t_start, length).copy_(chunk)


def _audio_range(start, src_start, n, t_dest, t_src, a_dest, a_src):
    """Map the video frame span onto the audio time axis.

    Returns (dest_audio_start, src_audio_start, audio_length).
    """
    d0 = int(start * a_dest / t_dest + 0.5)
    d1 = int((start + n) * a_dest / t_dest + 0.5)
    s0 = int(src_start * a_src / t_src + 0.5)
    m = min(d1 - d0, a_src - s0)
    return d0, s0, max(m, 0)


def _compatible(a, b, dim):
    """Same shape except along `dim` and the batch dim (src batch may be 1)."""
    if a.ndim != b.ndim or dim >= a.ndim:
        return False
    for i in range(1, a.ndim):
        if i != dim and a.shape[i] != b.shape[i]:
            return False
    return b.shape[0] == a.shape[0] or b.shape[0] == 1


class DigbyAVLatentOverwriteFrames(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="DigbyAVLatentOverwriteFrames",
            display_name="Digby AV Latent Overwrite Frames",
            category="DigbyTools",
            description=(
                "Copies video latent frames from latentSrc into latentDest, starting at "
                "the given latent frame index. Supports nested AV latents (video, audio). "
                "Optionally overwrites the corresponding audio span and/or generates a "
                "noise_mask that locks the overwritten regions."
            ),
            inputs=[
                io.Latent.Input("latentDest", tooltip="Latent that receives the frames (plain or nested AV)."),
                io.Latent.Input("latentSrc", tooltip="Latent whose frames are copied in (plain or nested AV)."),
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
                    "overwrite_audio",
                    default=False,
                    tooltip="Also overwrite the audio span that corresponds to the overwritten video frames "
                            "(mapped proportionally along the audio time axis). Requires both latents to be "
                            "nested AV latents.",
                ),
                io.Boolean.Input(
                    "generate_noise_mask",
                    default=False,
                    tooltip="Add a noise_mask to the output: 0.0 over the overwritten video frames (and over "
                            "the overwritten audio span if overwrite_audio is on), 1.0 elsewhere. "
                            "Existing compatible masks on latentDest are used as the base.",
                ),
            ],
            outputs=[io.Latent.Output()],
        )

    @classmethod
    def execute(cls, latentDest, latentSrc, latent_frame_index, overwrite_audio, generate_noise_mask) -> io.NodeOutput:
        dest, dest_rest, dest_nested = _split(latentDest["samples"])
        src, src_rest, src_nested = _split(latentSrc["samples"])

        # ---- validate video ----
        if dest.ndim != 5 or src.ndim != 5:
            raise ValueError(
                f"Expected 5D video latents [B, C, T, H, W], got dest video {tuple(dest.shape)} "
                f"and src video {tuple(src.shape)}."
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

        # ---- validate audio ----
        dest_audio = src_audio = None
        if overwrite_audio:
            if not (dest_nested and src_nested and len(dest_rest) > 0 and len(src_rest) > 0):
                raise ValueError(
                    "overwrite_audio requires both latentDest and latentSrc to be nested AV latents "
                    "(video, audio)."
                )
            dest_audio, src_audio = dest_rest[0], src_rest[0]
            if not _compatible(dest_audio, src_audio, AUDIO_T_DIM):
                raise ValueError(
                    f"Audio latent mismatch: dest {tuple(dest_audio.shape)} vs src {tuple(src_audio.shape)} "
                    f"(must match except along time dim {AUDIO_T_DIM}; src batch may be 1)."
                )

        t_dest, t_src = dest.shape[T_DIM], src.shape[T_DIM]

        # ---- resolve video range ----
        start = latent_frame_index
        if start < 0:
            start += t_dest
        src_start = 0
        if start < 0:  # still before frame 0 -> skip leading src frames
            src_start = -start
            start = 0

        n = max(min(t_src - src_start, t_dest - start), 0)

        # ---- resolve audio range ----
        a0 = a_src0 = m = 0
        if overwrite_audio and n > 0:
            a0, a_src0, m = _audio_range(
                start, src_start, n, t_dest, t_src,
                dest_audio.shape[AUDIO_T_DIM], src_audio.shape[AUDIO_T_DIM],
            )

        # ---- samples ----
        out = latentDest.copy()
        new_video = dest.clone()
        if n > 0:
            _copy_along(new_video, src, T_DIM, start, src_start, n)

        new_rest = list(dest_rest)
        if overwrite_audio and m > 0:
            new_audio = dest_audio.clone()
            _copy_along(new_audio, src_audio, AUDIO_T_DIM, a0, a_src0, m)
            new_rest[0] = new_audio
        out["samples"] = _join(new_video, tuple(new_rest), dest_nested)

        # ---- noise masks ----
        d_mask_video, d_mask_rest, d_mask_nested = _split(latentDest.get("noise_mask"))
        s_mask_video, s_mask_rest, s_mask_nested = _split(latentSrc.get("noise_mask"))
        d_mask_ok = (
            d_mask_video is not None and d_mask_video.ndim == 5
            and d_mask_video.shape[T_DIM] == t_dest
        )
        s_mask_ok = (
            s_mask_video is not None and s_mask_video.ndim == 5
            and s_mask_video.shape[T_DIM] == t_src
        )

        if generate_noise_mask:
            # Video mask
            if d_mask_ok:
                v_mask = d_mask_video.clone().to(dtype=torch.float32)
            else:
                v_mask = torch.ones(
                    (dest.shape[0], 1, t_dest, dest.shape[3], dest.shape[4]),
                    device=dest.device, dtype=torch.float32,
                )
            if n > 0:
                v_mask[:, :, start:start + n] = 0.0

            if dest_nested:
                rest_masks = []
                for i, comp in enumerate(dest_rest):
                    if d_mask_nested and i < len(d_mask_rest) and d_mask_rest[i].shape == comp.shape:
                        rm = d_mask_rest[i].clone().to(dtype=torch.float32)
                    else:
                        rm = torch.ones_like(comp, dtype=torch.float32)
                    rest_masks.append(rm)
                # Lock the overwritten audio span
                if overwrite_audio and m > 0:
                    rest_masks[0].narrow(AUDIO_T_DIM, a0, m).zero_()
                out["noise_mask"] = NestedTensor((v_mask, *rest_masks))
            else:
                out["noise_mask"] = v_mask
        elif d_mask_ok and s_mask_ok and n > 0:
            # Carry src's per-frame masks into dest's masks
            new_mask = d_mask_video.clone()
            _copy_along(new_mask, s_mask_video, T_DIM, start, src_start, n)

            new_mask_rest = list(d_mask_rest)
            if (
                overwrite_audio and m > 0
                and d_mask_nested and s_mask_nested
                and len(d_mask_rest) > 0 and len(s_mask_rest) > 0
                and d_mask_rest[0].shape == dest_audio.shape
                and s_mask_rest[0].shape == src_audio.shape
            ):
                am = d_mask_rest[0].clone()
                _copy_along(am, s_mask_rest[0], AUDIO_T_DIM, a0, a_src0, m)
                new_mask_rest[0] = am
            out["noise_mask"] = _join(new_mask, tuple(new_mask_rest), d_mask_nested)

        return io.NodeOutput(out)

