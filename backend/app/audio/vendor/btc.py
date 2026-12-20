"""BTC: Bi-directional Transformer for Chord recognition (network definition, inference only).

Adapted from https://github.com/jayg996/BTC-ISMIR19 (commit 2682317), described in
Park et al., "A Bi-Directional Transformer for Musical Chord Recognition", ISMIR 2019.
Parameter names match the published checkpoint. Training code, dropout and attention
visualisation were removed.

MIT License — Copyright (c) 2019 Jonggwon Park

Permission is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons
to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE
FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
"""

from __future__ import annotations

import hashlib
import io
import math
from pathlib import Path

import torch
from torch import nn

FEATURES = 144
TIMESTEPS = 108
HIDDEN = 128
LAYERS = 8
HEADS = 4
LARGE_VOCABULARY = 170
CHECKPOINT_URL = "https://raw.githubusercontent.com/jayg996/BTC-ISMIR19/2682317be668032e6e4b269ded36adaa2ad57df0/test/btc_model_large_voca.pt"
CHECKPOINT_SHA256 = "1673d23f8f9a55ae7f9e8b80a51da616debb22675b8d8b67ea6ce0ef37b0ab51"


def _timing_signal(length: int, channels: int) -> torch.Tensor:
    position = torch.arange(length, dtype=torch.float32)[:, None]
    scales = channels // 2
    increment = math.log(1.0e4) / (scales - 1)
    scaled = position * torch.exp(torch.arange(scales, dtype=torch.float32) * -increment)[None, :]
    return torch.cat([torch.sin(scaled), torch.cos(scaled)], dim=1)[None]


class LayerNorm(nn.Module):
    def __init__(self, features: int) -> None:
        super().__init__()
        self.gamma = nn.Parameter(torch.ones(features))
        self.beta = nn.Parameter(torch.zeros(features))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # Unbiased std on purpose: the checkpoint was trained with it.
        return self.gamma * (x - x.mean(-1, keepdim=True)) / (x.std(-1, keepdim=True) + 1e-6) + self.beta


class MultiHeadAttention(nn.Module):
    def __init__(self, mask: torch.Tensor) -> None:
        super().__init__()
        self.register_buffer("mask", mask, persistent=False)
        self.query_linear = nn.Linear(HIDDEN, HIDDEN, bias=False)
        self.key_linear = nn.Linear(HIDDEN, HIDDEN, bias=False)
        self.value_linear = nn.Linear(HIDDEN, HIDDEN, bias=False)
        self.output_linear = nn.Linear(HIDDEN, HIDDEN, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        batch, length, _ = x.shape

        def split(t: torch.Tensor) -> torch.Tensor:
            return t.view(batch, length, HEADS, HIDDEN // HEADS).transpose(1, 2)

        queries = split(self.query_linear(x)) * (HIDDEN // HEADS) ** -0.5
        logits = queries @ split(self.key_linear(x)).transpose(2, 3) + self.mask[..., :length, :length]
        context = logits.softmax(-1) @ split(self.value_linear(x))
        return self.output_linear(context.transpose(1, 2).reshape(batch, length, HIDDEN))


class Conv(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.conv = nn.Conv1d(HIDDEN, HIDDEN, kernel_size=3, padding=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.conv(x.transpose(1, 2)).transpose(1, 2)


class FeedForward(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.layers = nn.ModuleList([Conv(), Conv()])

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        for layer in self.layers:
            x = torch.relu(layer(x))
        return x


class AttentionBlock(nn.Module):
    def __init__(self, mask: torch.Tensor) -> None:
        super().__init__()
        self.multi_head_attention = MultiHeadAttention(mask)
        self.positionwise_convolution = FeedForward()
        self.layer_norm_mha = LayerNorm(HIDDEN)
        self.layer_norm_ffn = LayerNorm(HIDDEN)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x + self.multi_head_attention(self.layer_norm_mha(x))
        return x + self.positionwise_convolution(self.layer_norm_ffn(x))


class BidirectionalLayer(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        future = torch.triu(torch.full((TIMESTEPS, TIMESTEPS), -math.inf), 1)[None, None]
        self.attn_block = AttentionBlock(future)
        self.backward_attn_block = AttentionBlock(future.transpose(2, 3))
        self.linear = nn.Linear(HIDDEN * 2, HIDDEN)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.linear(torch.cat((self.attn_block(x), self.backward_attn_block(x)), dim=2))


class Encoder(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.register_buffer("timing", _timing_signal(TIMESTEPS, HIDDEN), persistent=False)
        self.embedding_proj = nn.Linear(FEATURES, HIDDEN, bias=False)
        self.self_attn_layers = nn.Sequential(*[BidirectionalLayer() for _ in range(LAYERS)])
        self.layer_norm = LayerNorm(HIDDEN)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.embedding_proj(x) + self.timing[:, : x.shape[1]]
        return self.layer_norm(self.self_attn_layers(x))


class OutputLayer(nn.Module):
    def __init__(self, classes: int) -> None:
        super().__init__()
        self.output_projection = nn.Linear(HIDDEN, classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.output_projection(x)


class BTC(nn.Module):
    """Input (batch, TIMESTEPS, FEATURES) of normalised log-CQT -> per-frame class logits."""

    def __init__(self, classes: int = LARGE_VOCABULARY) -> None:
        super().__init__()
        self.self_attn_layers = Encoder()
        self.output_layer = OutputLayer(classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.output_layer(self.self_attn_layers(x))


def load_btc(path: str) -> tuple[BTC, float, float]:
    """Load the published checkpoint. Returns the model and the feature mean/std.

    The file predates PyTorch's safe format, so reading it runs the pickle machine. Its hash is
    therefore checked on the exact bytes that get deserialised: anything else is refused.
    """
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != CHECKPOINT_SHA256:
        raise RuntimeError("BTC checkpoint hash mismatch; delete the file and download the models again.")
    checkpoint = torch.load(io.BytesIO(data), map_location="cpu", weights_only=False)
    model = BTC()
    missing, unexpected = model.load_state_dict(checkpoint["model"], strict=False)
    # The original class also defines an unused LSTM in the output layer.
    unexpected = [k for k in unexpected if ".lstm." not in k]
    if missing or unexpected:
        raise RuntimeError(f"Unexpected BTC checkpoint layout: missing={missing}, unexpected={unexpected}")
    return model.eval(), float(checkpoint["mean"]), float(checkpoint["std"])
