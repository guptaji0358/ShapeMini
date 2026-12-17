# Train ShapeMini

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/guptaji0358/ShapeMini/blob/master/python/training/colab/train_shapemini.ipynb)

Open it and press the run button (▶). It downloads the dataset from Hugging Face, fine-tunes Qwen3 4B Instruct on a Colab GPU, tests the result and saves it to Hugging Face as `shapemini-1` (merged weights) and `shapemini-1-GGUF` (`q4_k_m`, for running locally).

Progress is saved to `shapemini-1-checkpoints` on Hugging Face. After a disconnect, press ▶ again and it resumes.

First time only: add your Hugging Face write token as the Colab secret `HF_TOKEN` (key icon on the left). Never put a token in the notebook or in this repo. To train under another account, change the repo names at the top of the notebook code.

The base model is [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) by the Qwen team, Apache 2.0.
