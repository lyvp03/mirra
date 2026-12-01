// The fixed choices of the filter drawer (plan C2 section 4): the colours most products come
// in and the sizes of the seeded catalog. `name` is what the API matches; `key` its label.
export const FILTER_COLORS = [
  { name: "Kem", key: "cream", hex: "#efe7da" },
  { name: "Đen", key: "black", hex: "#1a1a1a" },
  { name: "Trắng", key: "white", hex: "#f6f4f2" },
  { name: "Xanh navy", key: "navy", hex: "#23324d" },
  { name: "Xanh nhạt", key: "lightBlue", hex: "#c4d8ec" },
  { name: "Hồng", key: "pink", hex: "#efb7c0" },
  { name: "Nâu", key: "brown", hex: "#7a5a45" },
  { name: "Be", key: "beige", hex: "#e4d6c3" },
] as const;

export const FILTER_SIZES = ["S", "M", "L", "XL", "Freesize", "35", "36", "37", "38", "39"];

/** The API ignores the case of a colour name. */
export function findFilterColor(name: string) {
  return FILTER_COLORS.find((color) => color.name.toLowerCase() === name.toLowerCase());
}
