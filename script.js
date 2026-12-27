const page = document.documentElement;
const $ = (selector) => document.querySelector(selector);
const hero = $("#hero");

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

// Buttons that show their examples one after the other
const nextExample = (button) => {
  const texts = button.dataset.texts.split("|");
  const at = Number(button.dataset.at ?? 0) % texts.length;
  button.dataset.at = at + 1;
  return texts[at];
};

/* ---- the place to try things ---- */

const size = $("#size");
let sizeChosen = false;
const zoom = (percent) => {
  size.value = percent;
  hero.style.setProperty("--zoom", percent / 100);
  fit(hero);
};
size.addEventListener("input", () => {
  sizeChosen = true;
  zoom(size.value);
});

// The same sentence in every font. A font is downloaded only when its row is near.
const wall = $(".wall");
const rows = [...document.querySelectorAll(".faces input")].map((input) => {
  const row = document.createElement("button");
  row.type = "button";
  const name = document.createElement("span");
  name.className = "name";
  name.lang = "en";
  name.textContent = input.closest("label").querySelector(".name").textContent;
  const line = document.createElement("span");
  line.className = "line";
  line.lang = "ar";
  row.append(name, line);
  row.addEventListener("click", () => {
    input.checked = true;
    input.dispatchEvent(new Event("change", { bubbles: true }));
    $(".sheet").scrollIntoView({ block: "start" });
    hero.focus({ preventScroll: true });
  });
  wall.append(row);
  return { row, line, input };
});

const LONGEST = 90;
const short = (text) => {
  const line = text.trim().replace(/\s+/g, " ") || hero.placeholder;
  return line.length > LONGEST ? `${line.slice(0, line.lastIndexOf(" ", LONGEST))} …` : line;
};
const written = () => {
  const text = short(hero.value);
  for (const { line } of rows) line.textContent = text;
  // A long text starts small, until the visitor picks a size
  if (!sizeChosen) zoom(hero.value.length > 160 ? 24 : hero.value.length > 60 ? 45 : 100);
};
const write = (text) => {
  hero.value = text;
  written();
  fit(hero);
};

const kinds = [...document.querySelectorAll(".kinds button")];
kinds[0].dataset.at = 1; // its first example is there from the start
const press = (pressed) => kinds.forEach((button) => button.setAttribute("aria-pressed", button === pressed));
for (const button of kinds) {
  button.addEventListener("click", () => {
    write(nextExample(button));
    press(button);
  });
}
hero.addEventListener("input", () => {
  written();
  press(null);
});

$("#lines").addEventListener("click", ({ currentTarget }) => {
  const plain = document.body.classList.toggle("plain");
  currentTarget.setAttribute("aria-pressed", plain);
});
$("#clear").addEventListener("click", () => {
  write("");
  press(null);
  hero.focus();
});

const mark = () => rows.forEach(({ row, input }) => row.setAttribute("aria-pressed", input.checked));
$(".faces").addEventListener("change", async ({ target }) => {
  mark();
  target.closest("label").scrollIntoView({ block: "nearest", inline: "nearest" });
  const name = `Smart ${target.value}`;
  await document.fonts.load(`1em "${name}"`, "ا");
  // The visitor may have picked another one meanwhile
  if (!target.checked) return;
  page.style.setProperty("--smart", `"${name}"`);
  fitAll();
});
mark();
written();

/* ---- large fonts wait until their part of the page is near ---- */

const near = new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of entries) {
    if (!isIntersecting) continue;
    const row = rows.find(({ line }) => line === target);
    if (row) target.style.fontFamily = `"Smart ${row.input.value}", "Page", sans-serif`;
    else target.classList.add("on");
    near.unobserve(target);
  }
}, { rootMargin: "300px" });
rows.forEach(({ line }) => near.observe(line));

for (const book of document.querySelectorAll(".book")) {
  const field = book.querySelector(".write");
  const more = book.querySelector(".more");
  near.observe(field);
  more.dataset.at = 1;
  more.addEventListener("click", () => {
    field.value = nextExample(more);
    fit(field);
  });
}

/* ---- fix the sentence ---- */

const answer = $("#fix");
const why = $("#why");
const correct = $(".why strong");
const rules = [...document.querySelectorAll(".rules button")];
let rule = rules[0];

const tidy = (text) => text.normalize("NFC").trim().replace(/ +/g, " ");
const judge = () => {
  const right = tidy(answer.value) === tidy(rule.dataset.right);
  correct.hidden = !right;
  if (right) rule.classList.add("solved");
};
const explain = () => {
  why.textContent = rule.dataset[page.lang];
  why.lang = page.lang;
};
const pick = (button) => {
  rule = button;
  rules.forEach((other) => other.setAttribute("aria-current", other === rule));
  answer.value = rule.dataset.wrong;
  explain();
  judge();
  fit(answer);
};
rules.forEach((button) => button.addEventListener("click", () => pick(button)));
answer.addEventListener("input", judge);
$("#show").addEventListener("click", () => {
  answer.value = rule.dataset.right;
  correct.hidden = true; // shown, not solved
  fit(answer);
});
$("#next").addEventListener("click", () => {
  const after = [...rules.slice(rules.indexOf(rule) + 1), ...rules];
  pick(after.find((button) => !button.classList.contains("solved")) ?? after[0]);
});
pick(rule);

/* ---- language ---- */

const titles = {
  ar: "مُصحِّح: خط يكشف أخطاءك وأنت تكتب",
  en: "Musahhih: a font that finds your Arabic mistakes as you type",
};
document.title = titles[page.lang];
$(".language").addEventListener("click", () => {
  page.lang = page.lang === "ar" ? "en" : "ar";
  page.dir = page.lang === "ar" ? "rtl" : "ltr";
  document.title = titles[page.lang];
  explain();
  history.replaceState(null, "", page.lang === "en" ? "?lang=en" : location.pathname);
});
