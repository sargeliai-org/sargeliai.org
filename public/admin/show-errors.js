// When a save fails, Sveltia only says how many fields have errors, in a message that soon
// disappears. Press its "Show Errors" button right away, which lists the fields and what is
// wrong with them, then the first field in that list, which scrolls to it.
let handled;
let jump = false;

new MutationObserver(() => {
  const showErrors = document.querySelector('.toast .alert.error button');
  if (showErrors && showErrors !== handled) {
    handled = showErrors;
    jump = true;
    showErrors.click();
  }

  const firstError = jump && document.querySelector('.panel button.ref:has(.validation)');
  if (firstError) {
    jump = false;
    firstError.click();
  }
}).observe(document.body, { childList: true, subtree: true });
