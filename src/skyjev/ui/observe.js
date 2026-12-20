// Deliberately small surface: the benchmark uses native buttons and plain text fields.
// Only geometry, accessibility-relevant state and visible text cross this boundary.
() => {
    const root = document.querySelector("main");
    if (!window.__skyRev) {
        const clock = {value: 0};
        new MutationObserver(() => clock.value++).observe(document.documentElement, {
            childList: true, subtree: true, attributes: true, characterData: true
        });
        window.__skyRev = clock;
    }
    const items = root.querySelectorAll("button, input[type=text], textarea");
    const nodes = Array.from(items, (el, ref) => {
        const r = el.getBoundingClientRect();
        if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) ||
            el.closest('[hidden], [inert], [aria-hidden="true"]') || r.width <= 0 || r.height <= 0)
            return null;
        const x = r.x + r.width / 2, y = r.y + r.height / 2;
        const visible = x >= 0 && x < innerWidth && y >= 0 && y < innerHeight;
        const button = el.tagName === "BUTTON";
        return {
            ref, role: button ? "button" : "textbox",
            label: (el.ariaLabel || el.innerText || el.placeholder || "").trim(),
            value: button ? "" : el.value,
            box: [r.x,r.y,r.width,r.height].map(Math.round),
            visible,
            enabled: !el.matches(":disabled") && !el.closest('[aria-disabled="true"]'),
            hit: visible && el.contains(document.elementFromPoint(x,y)),
            editable: !button && !el.readOnly
        };
    }).filter(Boolean);
    return {
        revision: window.__skyRev.value, text: root.innerText, nodes,
        viewport: [innerWidth,innerHeight], scroll: Math.round(scrollY),
        max_scroll: Math.max(0,document.documentElement.scrollHeight-innerHeight)
    };
}
