const page = document.documentElement;
const hero = document.querySelector("#hero");
const kinds = [...document.querySelectorAll(".kinds button")];

// Older browsers do not size a text field to its text
const fit = (field) => {
  if (CSS.supports("field-sizing", "content")) return;
  field.style.height = "auto";
  field.style.height = `${field.scrollHeight}px`;
};
const fields = document.querySelectorAll(".write");
const fitAll = () => fields.forEach(fit);
fields.forEach((field) => field.addEventListener("input", () => fit(field)));
addEventListener("resize", fitAll);
document.fonts.ready.then(fitAll);

// An example for each color
for (const button of kinds) {
  button.addEventListener("click", () => {
    hero.value = button.dataset.text;
    kinds.forEach((other) => other.setAttribute("aria-pressed", other === button));
    fit(hero);
  });
}
hero.addEventListener("input", () => kinds.forEach((button) => button.setAttribute("aria-pressed", false)));

document.querySelector(".faces").addEventListener("change", async (event) => {
  const name = `Smart ${event.target.value}`;
  await document.fonts.load(`1em "${name}"`, hero.value || "ا");
  // The visitor may have picked another one meanwhile
  if (!event.target.checked) return;
  page.style.setProperty("--smart", `"${name}"`);
  fitAll();
});

// The two book fonts are large, so they wait until their part of the page is near
const near = new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of entries) {
    if (!isIntersecting) continue;
    target.classList.add("on");
    near.unobserve(target);
  }
}, { rootMargin: "600px" });
document.querySelectorAll(".book .write").forEach((field) => near.observe(field));

// The upright film on upright screens
const video = document.querySelector("video");
const shape = matchMedia("(max-aspect-ratio: 4/5)").matches ? "tall" : "wide";
video.poster = `video/poster-${shape}.jpg`;
video.src = `video/musahhih-${shape}.mp4`;

const titles = {
  ar: "مُصحِّح: خط يكشف أخطاءك وأنت تكتب",
  en: "Musahhih: a font that finds your Arabic mistakes as you type",
};
document.title = titles[page.lang];
document.querySelector(".language").addEventListener("click", () => {
  page.lang = page.lang === "ar" ? "en" : "ar";
  page.dir = page.lang === "ar" ? "rtl" : "ltr";
  document.title = titles[page.lang];
  history.replaceState(null, "", page.lang === "en" ? "?lang=en" : location.pathname);
});
