"""Rebuild the source-dimension study, then audit and render the saved DXF."""
import json
from pathlib import Path

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ezdxf import bbox
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf.enums import TextEntityAlignment
from ezdxf.math import Vec2

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "data/project.json").read_text())
D = {name: row[1] for name, row in DATA["dimensions"].items()}
Z = {name: row[1] for name, row in DATA["elevations"].items()}
AX, DIM, TXT, FRAME = "Координационные оси", "Размеры", "Текст и обозначения", "Рамки"
LAYERS = {
    "Стены": (1, 50), "Окна": (5, 25), AX: (3, 18),
    "Двери и ворота": (4, 25), "Колонны": (30, 50), "Фундамент": (32, 50),
    "Плиты перекрытия": (200, 35), DIM: (7, 18), TXT: (7, 25),
    "Штриховка": (8, 13), FRAME: (7, 35),
}
# Page positions place independent drawing views in modelspace. They do not
# establish a longitudinal tie between the annex and the industrial hall.
SHEETS = [
    ("01-Корпус", (594, 420), 200, 0, "plan-korpus"),
    ("02-Бытовой блок", (420, 297), 100, 140000, "plan-blok"),
    ("03-Разрезы", (420, 297), 200, 200000, "razrezy"),
]


def number(value):
    return f"{value:,}".replace(",", " ")


def level(mm):
    return f"{'+' if mm > 0 else ''}{mm / 1000:.3f}".replace(".", ",")


class Sheet:
    def __init__(self, doc, spec):
        self.name, self.size, self.scale, self.offset, self.slug = spec
        self.doc = doc
        self.model = doc.modelspace()
        self.dimstyle = f"Размер-{self.scale}"
        if self.dimstyle not in doc.dimstyles:
            doc.dimstyles.new(self.dimstyle, dxfattribs={
                "dimtxsty": "CAD", "dimscale": self.scale, "dimtxt": 3.2,
                "dimasz": 1.8, "dimtsz": 1.6, "dimexe": 1.4, "dimexo": 1.1,
                "dimgap": 0.9, "dimtad": 1, "dimdec": 0, "dimtih": 0,
                "dimtoh": 0, "dimclrd": 256, "dimclre": 256, "dimclrt": 256,
            })
        width, height = self.size
        layout = doc.layouts.new(self.name)
        layout.page_setup(size=self.size, margins=(0, 0, 0, 0), units="mm")
        layout.dxf_layout.dxf.current_style_sheet = "monochrome.ctb"
        vp = layout.add_viewport(center=(width / 2, height / 2), size=self.size,
                                 view_center_point=self.point(width / 2, height / 2),
                                 view_height=height * self.scale,
                                 dxfattribs={"layer": "Видовые экраны"})
        vp.dxf.flags |= 16384  # Lock the calibrated viewport zoom.

    def point(self, x, y):
        return self.offset + self.scale * x, self.scale * y

    def line(self, a, b, layer=FRAME):
        return self.model.add_line(self.point(*a), self.point(*b), dxfattribs={"layer": layer})

    def text(self, x, y, value, height=3.3, align=TextEntityAlignment.LEFT):
        t = self.model.add_text(value, dxfattribs={
            "layer": TXT, "height": height * self.scale, "style": "CAD",
        })
        return t.set_placement(self.point(x, y), align=align)

    def dim(self, p1, p2, base, angle=0, extension=(False, False)):
        # Reuse the drawn axes for extension lines where they already coincide.
        obj = self.model.add_linear_dim(base=self.point(*base), p1=self.point(*p1),
                                        p2=self.point(*p2), angle=angle, dimstyle=self.dimstyle,
                                        override={"dimse1": int(not extension[0]), "dimse2": int(not extension[1])},
                                        dxfattribs={"layer": DIM})
        obj.render()

    def axis(self, a, b, label, lead=None):
        # The circle touches the leader at its circumference.
        av, bv = Vec2(a), Vec2(b)
        direction = (bv - av).normalize()
        self.line(av, bv, AX)
        if lead:
            target = Vec2(lead)
            direction = (target - bv).normalize()
            self.line(bv, target, TXT)
            bv = target
        radius = 4.7
        center = bv + direction * radius
        self.model.add_circle(self.point(*center), radius * self.scale, dxfattribs={"layer": TXT})
        self.text(*center, label, 3.0, TextEntityAlignment.MIDDLE_CENTER)

    def level_mark(self, x, y, key, side):
        # The point locates the actual level. Opposite sides separate nearby labels.
        mm = Z[key]
        yy = y + mm / self.scale
        length = 20 * side
        self.line((x - 3.5, yy), (x + 3.5, yy), DIM)
        self.line((x, yy), (x + 3 * side, yy + 3), DIM)
        self.line((x, yy), (x - 2 * side, yy + 2), DIM)
        self.line((x + 3 * side, yy + 3), (x + length, yy + 3), DIM)
        self.text(x + (4 if side > 0 else -19), yy + 4.4, level(mm), 3.1)

    def frame(self, heading, subtitle, number_):
        w, h = self.size
        self.model.add_lwpolyline([self.point(x, y) for x, y in (
            (20, 5), (w - 5, 5), (w - 5, h - 5), (20, h - 5))],
            close=True, dxfattribs={"layer": FRAME})
        self.text(30, h - 19, "СТО НА 800 ГРУЗОВЫХ АВТОМОБИЛЕЙ", 3.2)
        self.text(30, h - 36, heading, 6)
        self.text(30, h - 48, subtitle, 3.5)
        self.line((20, h - 55), (w - 5, h - 55))
        self.line((20, 25), (w - 5, 25))
        self.line((w - 132, 25), (w - 132, 5))
        self.line((w - 60, 25), (w - 60, 5))
        self.text(30, 16, "ТП " + DATA["project"], 3.8)
        self.text(30, 8.5, "Учебная проработка по каталожной карточке", 2.8)
        self.text(w - 126, 16, "Масштаб", 2.8)
        self.text(w - 126, 8.5, f"1:{self.scale}", 3.8)
        self.text(w - 54, 16, "Лист", 2.8)
        self.text(w - 54, 8.5, f"{number_} / 3", 3.8)


def main_plan(s):
    s.frame("Корпус. Размерная основа плана", "План на отм. 0,000   /   Крайние координационные оси", 1)
    x, y = 90, 133
    right = x + D["main_length"] / s.scale
    top = y + D["main_width"] / s.scale
    for px, label in [(x, "1"), (right, "15")]:
        s.axis((px, top + 8), (px, y - 33), label)
    for py, label in [(y, "А"), (top, "В")]:
        s.axis((right + 8, py), (x - 29, py), label)
    s.dim((x, y), (x, top), (x - 17, y), 90)
    s.dim((x, y), (right, y), (x, y - 22))
    s.dim((x, y), (x + D["local_left"] / s.scale, y), (x, y - 10), extension=(False, True))
    s.dim((right - D["local_right"] / s.scale, y), (right, y), (right, y - 10), extension=(True, False))
    s.text(33, 75, "Местные размеры", 4.4)
    s.text(33, 64, "По 6 000 мм у осей 1 и 15 показаны по нижней цепочке плана. Шаг промежуточных колонн требует разбивочного плана.")
    s.text(33, 52, "Оси определяют расстояния между разбивочными линиями. Наружные грани стен и контуры проёмов требуют привязок.")
    s.text(33, 36, "Источник   /   Карточка ТП, стр. 1–2 (с. 39–40 каталога).", 3.0)


def annex_plan(s):
    s.frame("Бытовой блок. Размерная основа плана", "Оси по планам на отм. 0,000 и +3,000", 2)
    x, y = 104, 93
    right = x + D["annex_length"] / s.scale
    top = y + D["annex_width"] / s.scale
    near = y - D["axis_gap"] / s.scale
    for px, label in [(x, "1/1"), (right, "3/1")]:
        s.axis((px, top + 6), (px, y - 25), label)
    for py, label in [(y, "Г"), (top, "Е")]:
        s.axis((right + 6, py), (x - 25, py), label)
    s.axis((x - 6, near), (right + 15, near), "В")
    s.dim((x, y), (x, top), (x - 14, y), 90)
    s.dim((x, near), (right, near), (x, y - 16))
    s.text(31, 47, f"В–Г = {number(D['axis_gap'])} мм. Продольное смещение оси 1/1 относительно оси 1 требует уточнения.", 3.3)
    s.text(31, 34, "Источник   /   Карточка ТП, стр. 1–2 (с. 39–40 каталога).", 3.0)


def sections(s):
    s.frame("Контрольные оси и отметки разрезов", "Схемы привязок   /   Линейные размеры в мм, высотные отметки в м", 3)
    s.text(31, 228, "1–1   Производственный зал", 4.3)
    s.text(258, 228, "2–2   Бытовой блок", 4.3)
    x, y = 47, 150
    right = x + D["main_width"] / s.scale
    for px, label in [(x, "А"), (right, "В")]:
        s.axis((px, y + Z["hall_upper"] / s.scale + 5), (px, y - 30), label)
    s.dim((x, y), (right, y), (x, y - 19))
    for key in ("hall_lower", "hall_upper"):
        s.level_mark(right - 23, y, key, 1)
    s.level_mark(x + 24, y, "grade", -1)
    s.level_mark(right - 23, y, "datum", 1)

    g = 294
    v = g - D["axis_gap"] / s.scale
    e = g + D["annex_width"] / s.scale
    s.axis((v, y + 34), (v, y - 27), "В", (v - 7, y - 34))
    s.axis((g, y + 34), (g, y - 32), "Г", (g + 4, y - 38))
    s.axis((e, y + 34), (e, y - 33), "Е")
    s.dim((g, y), (e, y), (g, y - 19))
    for k in ("datum", "upper_floor", "annex_mark"):
        s.level_mark(g + 11, y, k, 1)
    s.level_mark(e + 9, y, "grade", 1)
    s.text(31, 86, "Проверка поперечной цепочки", 4.2)
    s.text(31, 74, f"А–В   {number(D['main_width'])}     +     В–Г   {D['axis_gap']}     +     Г–Е   {number(D['annex_width'])}     =     А–Е   {number(D['full_width'])} мм", 3.7)
    s.text(31, 59, "На 1–1 учтены рукописные исправления. На 2–2 отметка +5,700 перенесена")
    s.text(31, 51, "как числовой уровень. Конструктивную грань для неё предстоит уточнить по рабочему разрезу.")
    s.text(31, 34, "Источники   /   Разрез 1–1 — стр. 1 (с. 39), разрез 2–2 — стр. 2 (с. 40).", 3.0)


def create(dxf):
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.header["$MEASUREMENT"] = 1
    doc.styles.new("CAD", dxfattribs={"font": "arial.ttf"})
    for name, (aci, lw) in LAYERS.items():
        doc.layers.new(name, dxfattribs={"color": aci, "lineweight": lw})
    doc.layers.new("Видовые экраны", dxfattribs={"plot": 0})
    # A common physical dash is used in all three views.
    doc.linetypes.new("ОСЕВАЯ", dxfattribs={"description": "Штрихпунктирная",
                       "pattern": [1850, 1400, -180, 90, -180]})
    doc.layers.get(AX).dxf.linetype = "ОСЕВАЯ"
    for spec, draw in zip(SHEETS, (main_plan, annex_plan, sections)):
        draw(Sheet(doc, spec))
    doc.layouts.set_active_layout(SHEETS[0][0])
    doc.layouts.delete("Layout1")
    doc.set_modelspace_vport(height=89000, center=(59400, 42000))
    doc.saveas(dxf)


def validate_and_render(dxf):
    doc = ezdxf.readfile(dxf)
    audit = doc.audit()
    assert not audit.errors and not audit.fixes
    assert doc.units == ezdxf.units.MM and doc.dxfversion == "AC1024"
    assert D["main_width"] + D["axis_gap"] + D["annex_width"] == D["full_width"]
    for name, (aci, weight) in LAYERS.items():
        layer = doc.layers.get(name)
        assert layer.color == aci and layer.dxf.lineweight == weight
    model = doc.modelspace()
    dims = sorted(round(d.get_measurement()) for d in model.query("DIMENSION"))
    expected = ["main_length", "main_width", "main_width", "local_left", "local_right",
                "annex_length", "annex_width", "annex_width"]
    assert dims == sorted(D[k] for k in expected), dims
    seen = set()
    for e in model:
        assert e.dxf.get("color", 256) == 256 and e.dxf.get("lineweight", -1) == -1
        if e.dxftype() == "LINE":
            ends = tuple(sorted((tuple(e.dxf.start), tuple(e.dxf.end))))
            assert ends[0] != ends[1] and ends not in seen
            seen.add(ends)
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK,
                        lineweight_scaling=1.2)
    for name, (w, h), scale, offset, slug in SHEETS:
        layout = doc.layouts.get(name)
        vp = [vp for vp in layout.query("VIEWPORT") if vp.dxf.id > 1]
        assert len(vp) == 1 and abs(vp[0].dxf.view_height / vp[0].dxf.height - scale) < 1e-8
        selected = [e for e in model if offset <= bbox.extents([e]).center.x < offset + w * scale]
        axis_lines = [e for e in selected if e.dxftype() == "LINE" and e.dxf.layer == AX]
        xx = sorted(e.dxf.start.x for e in axis_lines if e.dxf.start.x == e.dxf.end.x)
        yy = sorted(e.dxf.start.y for e in axis_lines if e.dxf.start.y == e.dxf.end.y)
        if slug == "plan-korpus":
            assert xx[1] - xx[0] == D["main_length"] and yy[1] - yy[0] == D["main_width"]
        elif slug == "plan-blok":
            assert xx[1] - xx[0] == D["annex_length"]
            assert yy[1] - yy[0] == D["axis_gap"] and yy[2] - yy[1] == D["annex_width"]
        else:
            assert xx[1] - xx[0] == D["main_width"]
            assert xx[3] - xx[2] == D["axis_gap"] and xx[4] - xx[3] == D["annex_width"]
            markers = sorted(e.dxf.start.y for e in selected if e.dxftype() == "LINE"
                             and e.dxf.layer == DIM and e.dxf.start.y == e.dxf.end.y
                             and abs(e.dxf.start.x - e.dxf.end.x) == 7 * scale)
            assert len(markers) == 8
            assert [v - markers[2] for v in markers] == sorted([
                Z["grade"], Z["grade"], Z["datum"], Z["datum"], Z["upper_floor"], Z["annex_mark"],
                Z["hall_lower"], Z["hall_upper"]])
        fig = plt.figure(figsize=(w / 25.4, h / 25.4))
        ax = fig.add_axes([0, 0, 1, 1])
        backend = MatplotlibBackend(ax)
        Frontend(RenderContext(doc), backend, config=cfg).draw_entities(selected)
        ax.set_xlim(offset, offset + w * scale)
        ax.set_ylim(0, h * scale)
        ax.set_aspect("equal")
        ax.axis("off")
        fig.savefig(ROOT / "previews" / (slug + ".png"), dpi=140, facecolor="white")
        plt.close(fig)
        print(f"{name}: 1:{scale}, {len(selected)} model entities")
    print(f"DXF audit: 0 errors, 0 fixes. Measured dimensions in mm: {dims}")


def parameter_table():
    out = ["# Исходные параметры ТП " + DATA["project"], "", DATA["building"] + ". " + DATA["edition"], "",
           "Названия файлов у вложений в сообщении не указаны. Ниже использованы номера изображений в порядке отправки. Нумерация страниц карточки отличается от сквозной нумерации каталога.", ""]
    out.extend(f"- **Источник {k}.** {v}." for k, v in DATA["sources"].items())
    out += ["", "| Параметр | Значение | Источник |", "|---|---|---|",
            f"| Обозначение типового проекта | {DATA['project']} | 1–3 |",
            f"| Назначение | {DATA['building']} | 1–3 |"]
    for k, v, p in DATA["dimensions"].values():
        out.append(f"| {k} | {number(v)} мм | {p} |")
    for k, v, p in DATA["elevations"].values():
        out.append(f"| {k} | {level(v)} м | {p} |")
    out.extend(f"| {k} | {v} | {p} |" for k, v, p in DATA["facts"])
    out += ["", "## Размеры, выбранные для учебных чертежей", "",
            "По разрешению пользователя толщины назначены для графической проработки. Стр. 3 задаёт материалы и серии. Подбор конкретных марок плит зависит от пролётов, нагрузок и опирания. Толщина утеплителя принята без теплотехнического расчёта.", "",
            "| Элемент | Размер, мм | Что измеряется |", "|---|---:|---|"]
    out.extend(f"| {k} | {v} | {note} |" for k, v, note in DATA["coursework_thickness_mm"])
    out += ["", "## Сведения для завершения курсовой", ""]
    out.extend(f"- **{k}.** {v}" for k, v in DATA["missing"])
    (ROOT / "Параметры.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    dxf = ROOT / "drawings" / "Исходная-геометрия.dxf"
    dxf.parent.mkdir(exist_ok=True)
    (ROOT / "previews").mkdir(exist_ok=True)
    create(dxf)
    validate_and_render(dxf)
    parameter_table()
