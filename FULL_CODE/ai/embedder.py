"""Sentence embeddings with multilingual-e5-small through ONNX Runtime (no PyTorch).

Works with tokenizers 0.x and 1.x, and with ONNX files exported either as plain
transformers models (output 'last_hidden_state') or as sentence-transformers
models (outputs 'token_embeddings' / 'sentence_embedding').
"""

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from config import EMB_DIR, EMB_ONNX_FILE, EMB_THREADS, TOKENIZER_FILE


def _make_encoder(tokenizer_file, max_len):
    """Return (encode_batch_function, pad_id) for whichever tokenizers version is installed."""
    tok = Tokenizer.from_file(str(tokenizer_file))
    if hasattr(tok, "enable_truncation"):  # tokenizers 0.x
        tok.no_padding()
        tok.enable_truncation(max_len)
        pad = tok.token_to_id("<pad>")
        return tok.encode_batch, (pad if pad is not None else 0)
    from tokenizers import Truncation  # tokenizers 1.x

    compiled = tok.compile()
    trunc = Truncation(max_length=max_len)
    pad = compiled.token_to_id("<pad>")
    return (lambda texts: compiled.encode_batch(texts, truncation=trunc, padding=None)), (pad if pad is not None else 0)


class E5Onnx:
    def __init__(
        self,
        folder=EMB_DIR,
        onnx_file=EMB_ONNX_FILE,
        tokenizer_file=TOKENIZER_FILE,
        max_len=256,
        threads=EMB_THREADS,
    ):
        self._encode, self.pad_id = _make_encoder(tokenizer_file, max_len)
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(folder / onnx_file), so, providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.sess.get_inputs()}
        outputs = {o.name: len(o.shape) for o in self.sess.get_outputs()}
        token_level = [n for n in ("last_hidden_state", "token_embeddings") if n in outputs]
        if token_level:
            self.out_name, self.pooled = token_level[0], False
        elif "sentence_embedding" in outputs:
            self.out_name, self.pooled = "sentence_embedding", True
        else:  # unknown export: use the first output
            self.out_name = next(iter(outputs))
            self.pooled = outputs[self.out_name] == 2

    def encode(self, texts, batch=16):
        out = []
        for i in range(0, len(texts), batch):
            enc = self._encode(texts[i : i + batch])
            width = max(len(e.ids) for e in enc)
            ids = np.full((len(enc), width), self.pad_id, dtype=np.int64)
            mask = np.zeros((len(enc), width), dtype=np.int64)
            for row, e in enumerate(enc):
                ids[row, : len(e.ids)] = e.ids
                mask[row, : len(e.ids)] = 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.input_names:
                feed["token_type_ids"] = np.zeros_like(ids)
            result = self.sess.run([self.out_name], feed)[0]
            if self.pooled:
                vec = result
            else:  # mean pooling over real tokens
                m = mask[..., None].astype(np.float32)
                vec = (result * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
            out.append(vec / np.linalg.norm(vec, axis=1, keepdims=True))
        return np.vstack(out).astype("float32")

    def query(self, q):
        return self.encode([f"query: {q}"])

    def passages(self, ps):
        return self.encode([f"passage: {p}" for p in ps])
