"""Load the trained U-Net from Hugging Face Hub.

Expects a repo containing `model.safetensors` + `config.json`, in the format the
training notebook's HF-export cell produces: config carries the smp.Unet constructor
args plus the normalization range used at train time (tile_size, db_min, db_max).
"""

import json
import os
import pathlib

import numpy as np
import segmentation_models_pytorch as smp
import torch
from huggingface_hub import hf_hub_download
from safetensors.torch import load_file


class LoadedModel:
    def __init__(self, model: torch.nn.Module, config: dict):
        self.model = model
        self.tile_size: int = config["tile_size"]
        self.db_min: float = config["db_min"]
        self.db_max: float = config["db_max"]

    def normalize(self, img: np.ndarray) -> np.ndarray:
        img = np.clip(img, self.db_min, self.db_max)
        return (img - self.db_min) / (self.db_max - self.db_min)


def load_model(device: str = "cpu") -> LoadedModel:
    source = os.environ["HF_REPO_ID"]  # a Hugging Face repo id, or a local folder holding the export
    if pathlib.Path(source).is_dir():
        config_path = pathlib.Path(source) / "config.json"
        weights_path = pathlib.Path(source) / "model.safetensors"
    else:
        token = os.environ.get("HF_TOKEN")  # unset is fine for a public repo
        config_path = hf_hub_download(source, "config.json", token=token)
        weights_path = hf_hub_download(source, "model.safetensors", token=token)
    config = json.loads(pathlib.Path(config_path).read_text())

    model = smp.Unet(
        encoder_name=config["encoder_name"],
        encoder_weights=None,  # weights come from the checkpoint, not ImageNet init
        in_channels=config["in_channels"],
        classes=config["classes"],
    )
    model.load_state_dict(load_file(weights_path))
    model.to(device).eval()

    return LoadedModel(model, config)
