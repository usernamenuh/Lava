const languages: Record<string, string> = {
  id: "Indonesia",
  jv: "Jawa",
  su: "Sunda",
  ban: "Bali",
  min: "Minang",
  mad: "Madura",
  bug: "Bugis",
  bbc: "Batak Toba",
  ace: "Aceh",
  bjn: "Banjar",
  mak: "Makassar",
  bew: "Betawi",
  pal: "Palembang",
  sas: "Sasak",
  auto: "Otomatis",
};

const types: Record<string, string> = {
  text: "Teks",
  voice: "Pesan suara",
  location: "Lokasi",
  alert: "Peringatan",
};

export const languageName = (code: string) => languages[code] || code;
export const inputName = (code: string) => types[code] || code;
export const intentName = (code: string) =>
  code.replaceAll("_", " ").replaceAll(":", " · ");

export function distribution(
  values?: Record<string, number>,
  label = (key: string) => key,
) {
  return Object.entries(values ?? {})
    .sort((a, b) => b[1] - a[1])
    .map(([key, count]) => ({ key, name: label(key), count }));
}
