import torch
from comfy_api.latest import ComfyExtension, io
from comfy.nested_tensor import NestedTensor

VIDEO_T_DIM = 2   # [B, C, T, H, W]
AUDIO_T_DIM = 3   # [B, C, F, T]


def _resize_time(t: torch.Tensor, dim: int, new_len: int, pad_value: float = 0.0) -> torch.Tensor:
    """Crop or right-pad `t` along `dim` to `new_len`."""
    cur = t.shape[dim]
    if new_len == cur:
        return t
    if new_len < cur:
        return t.narrow(dim, 0, new_len)
    pad_shape = list(t.shape)
    pad_shape[dim] = new_len - cur
    pad = torch.full(pad_shape, pad_value, dtype=t.dtype, device=t.device)
    return torch.cat([t, pad], dim=dim)


def _build_mask(existing, ref: torch.Tensor, dim: int, old_len: int, new_len: int) -> torch.Tensor:
    """
    Mask with channel dim = 1, same layout as `ref`.
    Original region keeps the existing mask (or 0 = keep if none); padded region = 1 (denoise).
    """
    shape = list(ref.shape)
    shape[1] = 1
    shape[dim] = old_len
    m = None
    if existing is not None:
        try:
            m = existing.to(device=ref.device, dtype=ref.dtype).expand(*shape).clone()
        except RuntimeError:
            m = None  # incompatible existing mask -> fall back to "keep"
    if m is None:
        m = torch.zeros(shape, dtype=ref.dtype, device=ref.device)
    return _resize_time(m, dim, new_len, pad_value=1.0)


class DigbyAVLatentExtendWithMask(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="DigbyAVLatentExtendWithMask",
            display_name="Digby AV Latent Extend (Pad + Noise Mask)",
            category="latent/av",
            description=(
                "Pads the end of a nested audio/video latent to a requested duration and "
                "generates noise masks (1 = denoise, 0 = keep)."
            ),
            inputs=[
                io.Latent.Input("av_latent", tooltip="Nested AV latent: (video, audio)."),
                io.Float.Input("length_seconds", default=5.0, min=0.1, max=600.0, step=0.1,
                               tooltip="Requested total duration in seconds."),
                io.Boolean.Input("generate_audio_mask", default=False,
                                 tooltip="On: audio mask keeps original audio (0) and denoises padding (1). "
                                         "Off: audio mask is all 1s (audio fully regenerated)."),
            ],
            outputs=[io.Latent.Output("av_latent"), io.Int.Output("latent_frames")],
        )

    @classmethod
    def execute(cls, av_latent, length_seconds, generate_audio_mask) -> io.NodeOutput:

        video_fps = 24.0
        audio_latents_per_second = 40.0
        
        samples = av_latent["samples"]
        if not isinstance(samples, NestedTensor) or len(samples.tensors) != 2:
            raise ValueError("av_latent must be a NestedTensor containing (video, audio).")
        video, audio = samples.tensors

        pixel_frames = max(5,length_seconds * video_fps)

        new_v_len = int((pixel_frames - 5) // 17 * 5  + 2)
        new_a_len = max(1, round(length_seconds * audio_latents_per_second))

        old_v_len = video.shape[VIDEO_T_DIM]
        old_a_len = audio.shape[AUDIO_T_DIM]

        new_video = _resize_time(video, VIDEO_T_DIM, new_v_len)
        new_audio = _resize_time(audio, AUDIO_T_DIM, new_a_len)

        existing = av_latent.get("noise_mask", None)
        ex_v = ex_a = None
        if isinstance(existing, NestedTensor) and len(existing.tensors) == 2:
            ex_v, ex_a = existing.tensors
        elif isinstance(existing, torch.Tensor):
            ex_v = existing

        video_mask = _build_mask(ex_v, video, VIDEO_T_DIM, old_v_len, new_v_len)

        if generate_audio_mask:
            audio_mask = _build_mask(ex_a, audio, AUDIO_T_DIM, old_a_len, new_a_len)
        else:
            shape = list(new_audio.shape)
            shape[1] = 1
            audio_mask = torch.ones(shape, dtype=new_audio.dtype, device=new_audio.device)

        out = {k: v for k, v in av_latent.items() if k not in ("samples", "noise_mask")}
        out["samples"] = NestedTensor((new_video, new_audio))
        out["noise_mask"] = NestedTensor((video_mask, audio_mask))
        return io.NodeOutput(out, new_v_len)

