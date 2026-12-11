/**
 * Citation helpers shared by the message stream and the evidence inspector.
 *
 * The model is asked to cite passages as [label:chunk], where label is the source
 * shown in its search results (a file path, or "file.xlsx#Sheet" for spreadsheets).
 */

// Something that looks like a file name with an extension, optionally #Sheet.
const LOOKS_LIKE_FILE = /^[^\s:[\]][^:[\]]*\.[A-Za-z0-9]{1,5}(#[^:[\]]+)?$/;
const PAGE_NOTE = /^pp?\.\s*\d+(\s*[-–]\s*\d+)?/i;

/**
 * Parse the inside of a [...] group into citations, or return null if it is not
 * a citation group. Handles "a.txt:0", "a.txt:0, b.csv:2" and labels that contain
 * commas or spaces when they are known labels from this answer.
 */
export function parseCitationGroup(inner, knownLabels = []) {
  const labels = [...new Set(knownLabels)].sort((a, b) => b.length - a.length);
  const out = [];
  let rest = inner.trim();

  while (rest.length) {
    let match = null;
    for (const label of labels) {
      if (rest.startsWith(`${label}:`)) {
        const digits = /^\d+/.exec(rest.slice(label.length + 1));
        if (digits) {
          match = { label, chunk: Number(digits[0]), length: label.length + 1 + digits[0].length };
          break;
        }
      }
    }
    if (!match) {
      const generic = /^([^,;:[\]]+?):(\d+)/.exec(rest);
      if (!generic || !LOOKS_LIKE_FILE.test(generic[1].trim())) return null;
      match = { label: generic[1].trim(), chunk: Number(generic[2]), length: generic[0].length };
    }
    out.push({ source: match.label, chunk: match.chunk });
    rest = rest.slice(match.length);

    const sep = /^\s*[,;]\s*/.exec(rest);
    if (sep) {
      rest = rest.slice(sep[0].length);
      const page = PAGE_NOTE.exec(rest);
      if (page) {
        rest = rest.slice(page[0].length).replace(/^\s*[,;]\s*/, "");
      }
    } else if (rest.trim()) {
      return null;
    } else {
      break;
    }
  }
  return out.length ? out : null;
}

function encodeLabel(label) {
  return encodeURIComponent(label).replace(
    /[()!'*]/g,
    (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`
  );
}

function escapeLinkText(text) {
  return text.replace(/([\\[\]*_`])/g, "\\$1");
}

export function citationHref({ source, chunk }) {
  return `#cite-${encodeLabel(source)}::${chunk}`;
}

export function parseCitationHref(href) {
  if (!href || !href.startsWith("#cite-")) return null;
  const payload = href.slice("#cite-".length);
  const sep = payload.lastIndexOf("::");
  if (sep === -1) return null;
  try {
    return { source: decodeURIComponent(payload.slice(0, sep)), chunk: Number(payload.slice(sep + 2)) };
  } catch {
    return null;
  }
}

/**
 * Turn [label:chunk] groups into internal markdown links, skipping fenced and
 * inline code. Brackets that are not citations (like [1:2]) are left alone.
 */
export function linkifyCitations(markdown, knownLabels = []) {
  if (!markdown) return "";
  const segments = markdown.split(/(```[\s\S]*?```|`[^`\n]+`)/g);
  return segments
    .map((segment, idx) => {
      if (idx % 2 === 1) return segment;
      return segment.replace(/\[([^[\]\n]+)\](?!\()/g, (whole, inner) => {
        const cites = parseCitationGroup(inner, knownLabels);
        if (!cites) return whole;
        return cites
          .map((c) => `[${escapeLinkText(`${c.source}:${c.chunk}`)}](${citationHref(c)})`)
          .join(", ");
      });
    })
    .join("");
}

export function knownLabelsFor(sources = []) {
  const labels = [];
  for (const s of sources) {
    labels.push(s.source);
    if (s.file) labels.push(s.file);
  }
  return labels;
}

/**
 * Find the retrieved passage a citation refers to.
 * Only exact matches count, plus one safe repair: a spreadsheet citation that
 * dropped its "#Sheet" part when exactly one sheet has that chunk number.
 */
export function resolveCitation(citation, sources = []) {
  if (!citation) return null;
  const chunk = Number(citation.chunk);
  const exact = sources.find((s) => s.source === citation.source && Number(s.chunk) === chunk);
  if (exact) return exact;
  if (!citation.source.includes("#")) {
    const sameFile = sources.filter(
      (s) => (s.file || s.source.split("#")[0]) === citation.source && Number(s.chunk) === chunk
    );
    if (sameFile.length === 1) return sameFile[0];
  }
  return null;
}

export function pageLabel(passage) {
  if (!passage || passage.page_start == null) return "";
  const end = passage.page_end ?? passage.page_start;
  return passage.page_start === end ? `p. ${passage.page_start}` : `pp. ${passage.page_start}-${end}`;
}
