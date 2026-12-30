export type TextDirection = "ltr" | "rtl";

const PERSIAN_SCRIPT = /[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]/g;

export function getTextDirection(value: string): TextDirection {
  const persianCharacterCount = value.match(PERSIAN_SCRIPT)?.length ?? 0;
  return persianCharacterCount >= 2 ? "rtl" : "ltr";
}
