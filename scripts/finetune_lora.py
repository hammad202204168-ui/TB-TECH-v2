"""LoRA fine-tune of a SMALL OPEN model on the citation-format set made by build_sft_data.py.

READ THIS FIRST
- Claude (the model this app calls) cannot be fine-tuned with this script. This trains a separate open model, for people who want a local, offline assistant.
- NOT RUN in the environment where this repository was prepared (no GPU there). The data builder is tested; this trainer is not. Expect to adjust versions.
- The data teaches answer FORMAT (grounded, cited, "the sources do not say"), not medical knowledge. Do not use the result for patient decisions.

  pip install "transformers>=4.44" "peft>=0.12" "trl>=0.10" datasets accelerate torch
  python scripts/build_sft_data.py --out data/sft
  python scripts/finetune_lora.py --data data/sft --base Qwen/Qwen2.5-0.5B-Instruct --out data/lora-tbtech --epochs 3
  python scripts/finetune_lora.py --data data/sft --out data/lora-tbtech --eval-only      # citation rate on the held-out documents
"""
import argparse, json, re
from pathlib import Path


def citation_rate(model, tok, rows, n=40):
    import torch
    ok = cited = refused = 0; tot = 0
    for r in rows[:n]:
        msgs = r["messages"][:2]; want_refusal = "do not answer" in r["messages"][2]["content"]
        ids = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt").to(model.device)
        with torch.no_grad(): out = model.generate(ids, max_new_tokens=160, do_sample=False)
        txt = tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True); tot += 1
        if want_refusal: ok += int("do not answer" in txt or "do not say" in txt)
        else:
            has = bool(re.search(r"\[S\d\]", txt)); cited += has; ok += has
    return dict(n=tot, correct_format=ok / max(tot, 1))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data/sft"); ap.add_argument("--base", default="Qwen/Qwen2.5-0.5B-Instruct"); ap.add_argument("--out", default="data/lora-tbtech")
    ap.add_argument("--epochs", type=float, default=3); ap.add_argument("--lr", type=float, default=2e-4); ap.add_argument("--eval-only", action="store_true"); a = ap.parse_args()
    import torch
    from datasets import load_dataset
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, PeftModel
    tok = AutoTokenizer.from_pretrained(a.base); dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(a.base, torch_dtype=dtype, device_map="auto" if torch.cuda.is_available() else None)
    test = [json.loads(l) for l in open(Path(a.data) / "test.jsonl", encoding="utf-8")]
    if not a.eval_only:
        from trl import SFTTrainer, SFTConfig
        ds = load_dataset("json", data_files=dict(train=str(Path(a.data) / "train.jsonl"), test=str(Path(a.data) / "test.jsonl")))
        cfg = SFTConfig(output_dir=a.out, num_train_epochs=a.epochs, learning_rate=a.lr, per_device_train_batch_size=2, gradient_accumulation_steps=8, logging_steps=10, save_strategy="no", bf16=torch.cuda.is_available(), report_to=[])
        lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM")
        print("before:", citation_rate(model, tok, test))
        tr = SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["test"], processing_class=tok, peft_config=lora); tr.train(); tr.model.save_pretrained(a.out); tok.save_pretrained(a.out)
        print("after:", citation_rate(tr.model, tok, test))
    else:
        print(citation_rate(PeftModel.from_pretrained(model, a.out), tok, test))


if __name__ == "__main__": main()
