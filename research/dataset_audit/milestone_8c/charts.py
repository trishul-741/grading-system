"""Standalone vector plots from aggregate counts, with deterministic geometry."""

from xml.sax.saxutils import escape


def text(x, y, value, *, size=15, anchor="start", fill="#172033"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'fill="{fill}">{escape(str(value))}</text>')


def svg(width, height, title, description, elements):
    body = "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="description">{escape(description)}</desc>',
        f'<rect width="{width}" height="{height}" fill="#fff"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
        text(24, 35, title, size=21),
        *elements, "</g>", "</svg>",
    ])
    return (body + "\n").encode("utf-8")


def plot_confusion(stats, origin):
    confusion = stats["confusion_matrix"]
    labels, matrix = confusion["labels"], confusion["counts"]
    maximum = max(value for row in matrix for value in row) or 1
    description = (f"{origin}. {stats['mutually_rateable_pairs']} mutually rateable of "
                   f"{stats['paired_criteria']} criterion pairs across {stats['source_groups']} source groups.")
    elements = [text(24, 65, description, size=13), text(300, 110, "E2 category", anchor="middle"),
                text(28, 236, "E1 category")]
    colors = ("#f1f5f9", "#dbeafe", "#93c5fd", "#1d4ed8", "#172554")
    for i, label in enumerate(labels):
        elements.append(text(145, 177 + i * 66, label, anchor="middle"))
        elements.append(text(234 + i * 66, 133, label, anchor="middle"))
        for j, count in enumerate(matrix[i]):
            x, y = 201 + j * 66, 144 + i * 66
            color = 0 if not count else 1 + (count * 4 - 1) // maximum
            elements.append(f'<rect x="{x}" y="{y}" width="66" height="66" '
                            f'fill="{colors[color]}" stroke="#fff"/>')
            elements.append(text(x + 33, y + 39, count, anchor="middle",
                                 fill="#fff" if color >= 3 else "#172033"))
    elements.append(text(24, 380, "Cells show counts in frozen A/B/C order.", size=13))
    return svg(800, 402, "Overall pre-adjudication confusion matrix", description, elements)


def plot_criterion_agreement(criteria, origin):
    x0, scale = 345, 3.6
    plot_bottom = 119 + 43 * len(criteria)
    elements = [text(24, 65, f"{origin}. Fractions show equal labels / mutually rateable pairs.", size=13)]
    for tick in range(0, 101, 25):
        x = x0 + tick * scale
        elements.extend([f'<path d="M{x:.1f} 102 V{plot_bottom}" stroke="#cbd5e1"/>',
                         text(f"{x:.1f}", 94, f"{tick}%", anchor="middle", size=12)])
    for i, item in enumerate(criteria):
        y = 122 + i * 43
        stats = item["agreement"]
        equal, n = stats["exact_agreement_count"], stats["mutually_rateable_pairs"]
        elements.append(text(24, y + 13, item["criterion"], size=14))
        if n:
            width = equal * 100 * scale / n
            elements.append(f'<rect x="{x0}" y="{y}" width="{width:.3f}" height="18" fill="#1d4ed8"/>')
        annotation = f"{equal}/{n} of {stats['paired_criteria']} pairs" if n else (
            f"Undefined (0 of {stats['paired_criteria']} pairs rateable)"
        )
        elements.append(text(722, y + 13, annotation, size=13))
    return svg(1020, plot_bottom + 24, "Exact grade agreement by criterion",
               "Independent evaluators, restricted to mutually rateable A/B/C pairs.", elements)
