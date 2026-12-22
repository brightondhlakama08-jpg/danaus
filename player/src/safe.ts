// A second allow-list, in the browser. The plugin sanitises on export, but the website
// loads stories from a server and must not rely on that alone.

const ALLOWED = new Set(["H2", "H3", "H4", "P", "STRONG", "EM", "A", "UL", "OL", "LI", "BR"]);
const DROP = new Set(["SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "SVG", "MATH", "TEMPLATE"]);

export function safeUrl(url: string): string {
  // Browsers ignore control characters inside a scheme, so strip them before checking.
  const compact = url.replace(/[\u0000- \u007f-\u009f]+/g, "");
  return /^(https?:\/\/|mailto:)/i.test(compact) ? compact : "";
}

function clean(node: Node, out: Node, doc: Document): void {
  node.childNodes.forEach((child) => {
    if (child.nodeType === Node.TEXT_NODE) {
      out.appendChild(doc.createTextNode(child.textContent ?? ""));
      return;
    }
    if (child.nodeType !== Node.ELEMENT_NODE) return;
    const element = child as Element;
    const tag = element.tagName.toUpperCase();
    if (DROP.has(tag)) return;
    if (!ALLOWED.has(tag)) {
      clean(element, out, doc);
      return;
    }
    const copy = doc.createElement(tag.toLowerCase());
    if (tag === "A") {
      const href = safeUrl(element.getAttribute("href") ?? "");
      if (!href) {
        clean(element, out, doc);
        return;
      }
      copy.setAttribute("href", href);
      copy.setAttribute("rel", "noopener noreferrer");
    }
    clean(element, copy, doc);
    out.appendChild(copy);
  });
}

/** Parse in an inert document, so nothing runs and no image loads. */
export function safeFragment(html: string): DocumentFragment {
  const inert = new DOMParser().parseFromString(html, "text/html");
  const fragment = document.createDocumentFragment();
  clean(inert.body, fragment, document);
  return fragment;
}
