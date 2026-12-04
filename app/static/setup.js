const form = document.querySelector("#setup-form");
const username = document.querySelector("#setup-username");
const password = document.querySelector("#setup-password");
const confirmation = document.querySelector("#setup-confirm-password");
const submit = document.querySelector("#setup-submit");
const errorMessage = document.querySelector("#setup-error");
const themeToggle = document.querySelector("#theme-toggle");
const themeStatus = document.querySelector("#theme-status");

function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.dataset.theme = theme;
  themeToggle.setAttribute("aria-pressed", String(isDark));
  themeToggle.setAttribute(
    "aria-label",
    isDark ? "Ativar tema claro" : "Ativar tema escuro",
  );
  document.querySelector('meta[name="theme-color"]').content =
    isDark ? "#0E0E1B" : "#F8F9FC";
}

let themeManuallySelected = false;
let savedTheme = null;
try {
  savedTheme = window.localStorage.getItem("sentinela-theme");
  themeManuallySelected = savedTheme === "light" || savedTheme === "dark";
} catch {
  themeStatus.textContent =
    "A preferência de tema não pode ser salva neste navegador.";
}

applyTheme(document.documentElement.dataset.theme);

themeToggle.addEventListener("click", () => {
  const theme =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  themeManuallySelected = true;
  applyTheme(theme);
  try {
    window.localStorage.setItem("sentinela-theme", theme);
    themeStatus.textContent = "";
  } catch {
    themeStatus.textContent =
      "Tema alterado, mas a preferência não poderá ser mantida.";
  }
});

window.matchMedia("(prefers-color-scheme: dark)").addEventListener(
  "change",
  (event) => {
    if (!themeManuallySelected) {
      applyTheme(event.matches ? "dark" : "light");
    }
  },
);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMessage.textContent = "";
  confirmation.setCustomValidity(
    confirmation.value === password.value ? "" : "As senhas não coincidem.",
  );
  if (!form.reportValidity()) return;

  submit.disabled = true;
  submit.setAttribute("aria-busy", "true");
  try {
    const response = await fetch("/api/auth/setup", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        username: username.value,
        password: password.value,
      }),
    });
    if (!response.ok) {
      let detail = `Não foi possível criar o usuário (${response.status}).`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        // Keep the HTTP status message when the response is not JSON.
      }
      throw new Error(detail);
    }

    window.location.assign("/static/index.html");
  } catch (error) {
    errorMessage.textContent = error.message;
    submit.disabled = false;
    submit.removeAttribute("aria-busy");
  }
});
