const form = document.querySelector("#setup-form");
const username = document.querySelector("#setup-username");
const password = document.querySelector("#setup-password");
const confirmation = document.querySelector("#setup-confirm-password");
const submit = document.querySelector("#setup-submit");
const errorMessage = document.querySelector("#setup-error");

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

    window.location.assign("/");
  } catch (error) {
    errorMessage.textContent = error.message;
    submit.disabled = false;
    submit.removeAttribute("aria-busy");
  }
});
