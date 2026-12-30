import { Children, Fragment, isValidElement, cloneElement, type ReactNode } from "react";

// One Latin/number token: "GN2U1698A1", "93.889%", "-1.5", "4G", "E-RAB", "2.162 Mbps".
// Spaces, colons and parentheses stay outside, so the right-to-left paragraph orders and mirrors them.
const LTR_RUN = /[+-]?[A-Za-z0-9](?:[A-Za-z0-9_.,/%×+-]*[A-Za-z0-9%])?(?: (?:Mbps|kbps|Gbps|GB|TB|MB|PB|ms|dBm|dB|Erlang|Erl)(?![A-Za-z]))?/g;
const HAS_LATIN_OR_DIGIT = /[A-Za-z0-9]/;

/**
 * Persian text with embedded English/number runs. Each run is isolated left-to-right, so the
 * browser's bidi algorithm cannot move numbers or parentheses to the wrong side of a cell name.
 */
export function RichText({ text, rtl }: { text: unknown; rtl: boolean }) {
  const value = String(text ?? "");
  if (!rtl) return <bdi dir="ltr">{value}</bdi>;
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of value.matchAll(LTR_RUN)) {
    const start = match.index ?? 0;
    if (!HAS_LATIN_OR_DIGIT.test(match[0])) continue;
    if (start > last) parts.push(value.slice(last, start));
    parts.push(<bdi key={start} dir="ltr" className="ltr-run">{match[0]}</bdi>);
    last = start + match[0].length;
  }
  if (last < value.length) parts.push(value.slice(last));
  return <span dir="rtl" className="rich-text">{parts}</span>;
}

/** Apply RichText to the plain-string children of a markdown element (p, li, td...). */
export function isolate(children: ReactNode, rtl: boolean): ReactNode {
  return Children.map(children, (child) => {
    if (typeof child === "string") return <RichText text={child} rtl={rtl} />;
    if (isValidElement<{ children?: ReactNode }>(child) && child.props.children !== undefined && child.type !== "code") {
      return cloneElement(child, undefined, isolate(child.props.children, rtl));
    }
    return <Fragment>{child}</Fragment>;
  });
}
