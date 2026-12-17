# shapemini-1 training

Fine-tunes Qwen3 4B Instruct into `shapemini-1`, the planning model of ShapeMini, on a free Google Colab GPU.

- Data comes from the Hugging Face dataset repo set in the notebook (`train.jsonl`, `val.jsonl`, `test.jsonl`).
- The trained model is saved back to Hugging Face: merged weights, plus a `q4_k_m` GGUF for running locally.

## Run

1. Open `train_shapemini.ipynb` in Colab. It is part of the ShapeMini codebase on GitHub:
   `https://colab.research.google.com/github/guptaji0358/ShapeMini/blob/master/python/training/colab/train_shapemini.ipynb`
2. Runtime > Change runtime type > T4 GPU.
3. Add your Hugging Face write token as the Colab secret `HF_TOKEN`. Never put a token in the notebook or in this repo.
4. Runtime > Run all. After a disconnect, run all again; it resumes from the checkpoint in your Google Drive.

The base model is [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) by the Qwen team, Apache 2.0.
