from comfy_api.latest import ComfyExtension, io
from .DigbyKeyframer import DigbyKeyframer
from .ltx_nodes import DigbyLTXVLatentPrep, DigbyLTXVAddGuidesFromBatch
from .krea2_nodes import DigbyKrea2Patch, DigbyRange
from .twostage_sampler import Digby2StageKSampler
from .misc_nodes import DigbyH3ResolutionPicker
from .swap_halves_node import DigbySwapImageLeftRight
from .latent_overwrite import DigbyLatentOverwriteFrames
from .av_latent_overwrite import DigbyAVLatentOverwriteFrames
from .av_latent_pad import DigbyAVLatentExtendWithMask

class DigbyToolsExtension(ComfyExtension):
    async def get_node_list(self):
        return [
            DigbyKeyframer, 
            DigbyLTXVLatentPrep,
            DigbyLTXVAddGuidesFromBatch,
            DigbyKrea2Patch,
            DigbyRange,
            Digby2StageKSampler,
            DigbyH3ResolutionPicker,
            DigbySwapImageLeftRight,
            DigbyLatentOverwriteFrames,
            DigbyAVLatentOverwriteFrames,
            DigbyAVLatentExtendWithMask,
            ]
