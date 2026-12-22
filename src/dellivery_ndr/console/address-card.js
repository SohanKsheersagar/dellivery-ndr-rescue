import { api, byId } from "./ui.js";

/** Wire the inline four-field address form to chat state and submission. */
export function addressCard(url, { onBefore, onAfter, onRefresh } = {}) {
  const form = byId("address-card");
  const errorEl = byId("address-error");
  const submitBtn = byId("address-submit");
  const fields = {
    line1: form.elements.namedItem("line1"),
    landmark: form.elements.namedItem("landmark"),
    city: form.elements.namedItem("city"),
    pincode: form.elements.namedItem("pincode"),
  };
  let cityDirty = false;
  let submitting = false;
  let busy = false;

  fields.city.addEventListener("input", () => {
    cityDirty = true;
  });

  function clearError() {
    errorEl.hidden = true;
    errorEl.textContent = "";
  }

  function showError(message) {
    errorEl.textContent = message;
    errorEl.hidden = false;
  }

  function updateDisabled() {
    submitBtn.disabled = submitting || busy;
  }

  function sync(state, isBusy = false) {
    busy = Boolean(isBusy);
    const shouldShow = Boolean(
      state && state.needs_address && !state.blocked && !state.takeover && state.phase === "collecting",
    );
    if (!shouldShow) {
      form.hidden = true;
      clearError();
      updateDisabled();
      return;
    }
    form.hidden = false;
    const hint = typeof state.city_hint === "string" ? state.city_hint.trim() : "";
    if (!cityDirty && !fields.city.value && hint) {
      fields.city.value = hint;
    }
    updateDisabled();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitting || busy || !url) return;
    submitting = true;
    updateDisabled();
    onBefore?.();
    const body = {
      line1: fields.line1.value.trim(),
      landmark: fields.landmark.value.trim(),
      city: fields.city.value.trim(),
      pincode: fields.pincode.value.trim(),
    };
    try {
      const result = await api(url + "/address", body);
      clearError();
      form.reset();
      cityDirty = false;
      form.hidden = true;
      submitting = false;
      updateDisabled();
      onAfter?.(result);
      await onRefresh?.();
    } catch (error) {
      showError(error.status ? error.message : "Connection interrupted. Please try again.");
      submitting = false;
      updateDisabled();
      onAfter?.(null);
      if (error.status === 409) await onRefresh?.();
    }
  });

  return { sync };
}
