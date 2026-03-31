import torch
import torch.nn as nn
from transformers import AutoTokenizer, AutoModel

device = torch.device("cpu")

class LMModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.tokenizer = AutoTokenizer.from_pretrained("distilbert-base-uncased")
        self.encoder = AutoModel.from_pretrained("distilbert-base-uncased")
        self.fc = nn.Linear(self.encoder.config.hidden_size, 2)

    def forward(self, input_ids, attention_mask):
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        return self.fc(out.last_hidden_state[:, 0])

# LOAD MODEL ONCE
model = LMModel()
model.load_state_dict(torch.load("models/best_lm.pt", map_location=device))
model.eval()

def predict(text):
    enc = model.tokenizer(
        text,
        return_tensors="pt",
        truncation=True,
        padding="max_length",
        max_length=128
    )

    with torch.no_grad():
        logits = model(enc["input_ids"], enc["attention_mask"])
        probs = torch.softmax(logits, dim=1)[0]

    pred = torch.argmax(probs).item()
    conf = torch.max(probs).item()

    return ("Bot" if pred == 1 else "Human"), float(conf)