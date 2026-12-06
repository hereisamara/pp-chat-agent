"""Generate the architecture guide's editable SVG and readable PNG figures.

Run with a Python environment containing Pillow. No network or model inference.
"""
import html
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "diagrams"
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
INK, MUTED, LINE = "#182C42", "#465C72", "#667D94"


class Figure:
    def __init__(self, height, title, subtitle):
        self.image = Image.new("RGB", (1500, height), "#FFFFFF")
        self.draw = ImageDraw.Draw(self.image)
        self.svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="%s" viewBox="0 0 1500 %s">' % (height, height),
                    '<rect width="100%" height="100%" fill="white"/>']
        self.text(50, 36, title, 38, bold=True)
        self.text(50, 91, subtitle, 23, color=MUTED)

    def text(self, x, y, text, size=24, bold=False, color=INK):
        font = ImageFont.truetype(BOLD if bold else FONT, size)
        self.draw.text((x, y), text, font=font, fill=color, anchor="lt")
        self.svg.append('<text x="%s" y="%s" dominant-baseline="hanging" font-family="Arial, sans-serif" font-size="%s" font-weight="%s" fill="%s">%s</text>' %
                        (x, y, size, "700" if bold else "400", color, html.escape(text)))

    def rect(self, x, y, width, height, fill="#F1F6FB", outline="#A7BACC"):
        self.draw.rounded_rectangle((x, y, x + width, y + height), radius=16, fill=fill, outline=outline, width=2)
        self.svg.append('<rect x="%s" y="%s" width="%s" height="%s" rx="16" fill="%s" stroke="%s" stroke-width="2"/>' %
                        (x, y, width, height, fill, outline))

    def box(self, x, y, width, height, title, lines, fill="#F1F6FB"):
        self.rect(x, y, width, height, fill)
        for text, size, offset, bold in [(title, 26, 22, True)] + [(s, 20, 64 + i * 30, False) for i, s in enumerate(lines)]:
            font = ImageFont.truetype(BOLD if bold else FONT, size)
            if self.draw.textlength(text, font=font) > width - 36:
                raise ValueError("Diagram text too wide: " + text)
            if offset + size > height:
                raise ValueError("Diagram text too tall: " + text)
            self.text(x + 18, y + offset, text, size, bold)

    def arrow(self, points, label=None, label_at=None):
        self.draw.line(points, fill=LINE, width=3)
        self.svg.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="3"/>' %
                        (" ".join("%s,%s" % p for p in points), LINE))
        (px, py), (x, y) = points[-2:]
        angle = math.atan2(y - py, x - px)
        head = [(x, y), (x - 13 * math.cos(angle - .45), y - 13 * math.sin(angle - .45)),
                (x - 13 * math.cos(angle + .45), y - 13 * math.sin(angle + .45))]
        self.draw.polygon(head, fill=LINE)
        self.svg.append('<polygon points="%s" fill="%s"/>' % (" ".join("%.2f,%.2f" % p for p in head), LINE))
        if label:
            self.text(*label_at, label, 21, color=MUTED)

    def save(self, name):
        OUT.mkdir(parents=True, exist_ok=True)
        self.image.save(OUT / (name + ".png"))
        (OUT / (name + ".svg")).write_text("\n".join(self.svg + ["</svg>"]) + "\n")


def architecture():
    f = Figure(890, "One conversational agent with six tools", "Process boundaries and storage in the current implementation")
    f.box(40, 315, 300, 150, "Terminal client", ["client.py", "Messages and confirmation"])
    f.rect(440, 205, 590, 350, "#F5F8FB")
    f.text(465, 230, "One Python server process", 30, bold=True)
    for i, line in enumerate(["HTTP handler                         server.py",
                              "Agent controller                    agent.py",
                              "Tool executor and catalog      commerce.py",
                              "Provider adapter                    providers.py",
                              "Provider choice: scripted Demo OR Ollama"]):
        f.text(465, 295 + i * 45, line, 24 if i < 4 else 22)
    f.box(1130, 315, 330, 150, "Ollama inference", ["Separate model service", "When Ollama is enabled"], "#F1F7F3")
    f.box(440, 680, 300, 140, "SQLite file", ["esci_chat.sqlite3", "Sessions and request replay"])
    f.box(800, 680, 360, 140, "Catalog JSON", ["data/esci/products.json", "In-memory BM25 index"])
    f.arrow([(340, 390), (440, 390)], "HTTP", (354, 350))
    f.arrow([(1030, 390), (1130, 390)], "HTTP", (1045, 350))
    f.arrow([(590, 555), (590, 680)], "Read and commit", (390, 609))
    f.arrow([(970, 555), (970, 680)], "Load and search", (1000, 609))
    f.text(50, 851, "Catalog text supports recommendations. Current price, stock and policies remain unknown.", 23, color=MUTED)
    f.save("architecture")


def agent_loop():
    f = Figure(1080, "How one turn uses a model and tools", "The same controller runs either the real model provider or the scripted routing provider")
    f.box(40, 170, 300, 130, "New user message", ["Load saved conversation", "Append customer message"])
    f.box(440, 170, 400, 130, "Call provider", ["System + history + schemas", "Receive assistant message"])
    f.box(1000, 170, 350, 130, "Tool calls requested", ["Inspect structured calls", "Do not execute model text"])
    f.box(1000, 440, 350, 140, "Validate tool request", ["Allowed name and arguments", "Run allowed calls in order"])
    f.box(440, 440, 400, 140, "Execute business tool", ["Catalog read or draft state", "Return result or validation error"])
    f.box(440, 710, 400, 140, "Append tool results", ["Results become model context", "Continue within loop budgets"])
    f.box(1000, 710, 350, 140, "Accept final answer", ["No tool calls in this response", "Require nonempty text"])
    f.box(1000, 910, 350, 130, "Commit completed turn", ["Snapshot and replay response", "Return reply and trace"])
    f.arrow([(340, 235), (440, 235)])
    f.arrow([(840, 235), (1000, 235)])
    f.arrow([(1175, 300), (1175, 440)], "Yes", (1190, 360))
    f.arrow([(1000, 510), (840, 510)])
    f.arrow([(640, 580), (640, 710)])
    f.arrow([(440, 780), (380, 780), (380, 235), (440, 235)], "Repeat", (282, 625))
    f.arrow([(1350, 235), (1430, 235), (1430, 780), (1350, 780)], "No", (1380, 335))
    f.arrow([(1175, 850), (1175, 910)])
    f.text(50, 935, "Failure path", 25, bold=True)
    f.text(50, 977, "Roll back draft state, retain diagnostic events", 23, color=MUTED)
    f.text(50, 1010, "Six model rounds and twelve tool calls per turn", 23, color=MUTED)
    f.save("agent_loop")


def data_evaluation():
    f = Figure(1020, "Keep product evidence separate from evaluation labels", "Public data import prepares two workflows: customer assistance and retrieval measurement")
    f.box(50, 165, 350, 130, "Published ESCI mirror", ["Real products and queries", "Original relevance judgments"])
    f.box(505, 165, 450, 130, "Importer and data audit", ["Cache, normalize and quarantine", "Preserve original split and IDs"])
    f.box(1080, 165, 370, 130, "Source manifest", ["Raw responses and hashes", "License, notice and exclusions"])
    f.box(50, 470, 350, 130, "Products JSON", ["873 retained product records", "Text, IDs and provenance"])
    f.box(575, 470, 350, 130, "Queries JSON", ["Queries and candidate IDs", "Original train and test splits"])
    f.box(1100, 470, 350, 150, "Judgments JSON", ["3,420 relevance judgments", "Exact, Substitute, Complement", "and Irrelevant"], "#F1F7F3")
    f.box(50, 795, 350, 150, "Chat runtime", ["Search product evidence", "Model sees tool results", "No relevance labels loaded"])
    f.box(840, 795, 610, 150, "Offline evaluation", ["Rank observed judged candidates", "Compare predictions with original labels", "Save metrics and per-query results"], "#F1F7F3")
    f.arrow([(400, 230), (505, 230)])
    f.arrow([(955, 230), (1080, 230)])
    f.arrow([(730, 295), (730, 380), (225, 380), (225, 470)])
    f.arrow([(730, 295), (730, 380), (750, 380), (750, 470)])
    f.arrow([(730, 380), (1275, 380), (1275, 470)])
    f.arrow([(225, 600), (225, 795)])
    f.arrow([(400, 535), (475, 535), (475, 665), (940, 665), (940, 795)])
    f.arrow([(750, 600), (750, 725), (1115, 725), (1115, 795)])
    f.arrow([(1275, 620), (1275, 795)])
    f.text(50, 977, "The bounded dataset slice can contain incomplete query groups. Scores apply to observed candidates.", 23, color=MUTED)
    f.save("data_evaluation")


if __name__ == "__main__":
    architecture()
    agent_loop()
    data_evaluation()
    guide = (Path(__file__).parent.parent / "ARCHITECTURE.md").read_text()
    blocks = re.findall(r"```mermaid\n(.*?)```", guide, re.S)
    for name, block in zip(("message_sequence", "workflow_states"), blocks):
        (OUT / (name + ".mmd")).write_text(block)
    print("Wrote three SVG/PNG figures and two Mermaid sources to", OUT)
