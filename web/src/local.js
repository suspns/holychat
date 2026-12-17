// Small deterministic offline tools. These functions have no network access.
const phrases = [
  ["Hello", "नमस्ते", "নমস্কার"],
  ["How are you", "आप कैसे हैं", "তুমি কেমন আছো"],
  ["I am fine", "मैं ठीक हूँ", "আমি ভালো আছি"],
  ["Thank you", "धन्यवाद", "ধন্যবাদ"],
  ["Yes", "हाँ", "হ্যাঁ"],
  ["No", "नहीं", "না"],
  ["Okay", "ठीक है", "ঠিক আছে"],
  ["Good morning", "सुप्रभात", "সুপ্রভাত"],
  ["Good night", "शुभ रात्रि", "শুভ রাত্রি"],
  ["Call me", "मुझे कॉल करो", "আমাকে ফোন করো"],
  ["I am busy", "मैं व्यस्त हूँ", "আমি ব্যস্ত"],
  ["See you tomorrow", "कल मिलते हैं", "কাল দেখা হবে"],
  ["I am on my way", "मैं रास्ते में हूँ", "আমি আসছি"],
  ["Sorry", "माफ़ करना", "দুঃখিত"],
  ["Where are you", "तुम कहाँ हो", "তুমি কোথায়"],
  ["I will call you later", "मैं बाद में कॉल करूँगा", "আমি পরে ফোন করব"],
  ["Please wait", "कृपया प्रतीक्षा करें", "একটু অপেক্ষা করো"],
  ["See you soon", "जल्द मिलते हैं", "শীঘ্রই দেখা হবে"],
];
const langs = ["en", "hi", "bn"];
export const language = (t) =>
  /[\u0980-\u09ff]/u.test(t) ? "bn" : /[\u0900-\u097f]/u.test(t) ? "hi" : "en";
const normalize = (t) =>
  t
    .normalize()
    .toLowerCase()
    .trim()
    .replace(/[?!.,।]+$/gu, "");
export function suggest(t) {
  const rows = t.includes("?")
    ? [4, 5, 15]
    : /hello|hi\b|नमस्ते|নমস্কার/i.test(t)
      ? [0, 1, 7]
      : [6, 3, 15];
  return rows.map((i) => phrases[i][langs.indexOf(language(t))]);
}
export function phrase(t, target) {
  return phrases.find((row) =>
    row.some((x) => normalize(t) === normalize(x)),
  )?.[langs.indexOf(target)];
}
export function summary(lines) {
  const list = [
    ...new Set(
      lines
        .slice(-30)
        .map((x) => x.trim())
        .filter(Boolean),
    ),
  ];
  if (!list.length) return "No text messages in this chat.";
  const freq = new Map();
  const words = list.map((line) => [
    ...new Set(line.toLowerCase().match(/[\p{L}\p{M}\p{N}]{3,}/gu) || []),
  ]);
  for (const line of words)
    for (const w of line) freq.set(w, (freq.get(w) || 0) + 1);
  return list
    .map((t, i) => ({
      t,
      i,
      score:
        words[i].reduce((sum, w) => sum + freq.get(w), 0) /
          Math.sqrt(1 + words[i].length) +
        (/[0-9?]|today|tomorrow|কাল|कल/i.test(t) ? 2 : 0) +
        i / list.length,
    }))
    .sort((a, b) => b.score - a.score)
    .slice(0, 3)
    .sort((a, b) => a.i - b.i)
    .map((m) => "• " + m.t.slice(0, 320))
    .join("\n");
}
