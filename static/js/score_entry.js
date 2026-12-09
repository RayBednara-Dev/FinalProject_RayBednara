// Hole-by-hole score entry: the − / + buttons next to each player's box.
// An empty box starts at par, so a par is one tap and a bogey is two.
(function () {
  const form = document.getElementById('hole-form');
  if (!form) return;
  const par = parseInt(form.dataset.par, 10) || 4;

  form.querySelectorAll('.stepper').forEach(function (group) {
    const input = group.querySelector('input');
    group.querySelectorAll('[data-step]').forEach(function (button) {
      button.addEventListener('click', function () {
        const step = parseInt(button.dataset.step, 10);
        let value = parseInt(input.value, 10);
        if (Number.isNaN(value)) {
          value = par;
        } else {
          value += step;
        }
        input.value = Math.min(20, Math.max(1, value));
      });
    });
  });
})();
