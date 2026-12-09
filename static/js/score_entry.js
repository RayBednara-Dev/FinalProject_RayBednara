// Hole-by-hole score entry: the − / + buttons next to each player's box.
// A new hole starts everyone at par (shown in grey until it's changed), so a
// par is no taps and a birdie or bogey is one. An emptied box starts at par again.
(function () {
  const form = document.getElementById('hole-form');
  if (!form) return;
  const par = parseInt(form.dataset.par, 10) || 4;

  function touch(input) {
    input.classList.remove('score-default');
    delete input.dataset.default;
  }

  form.querySelectorAll('.stepper').forEach(function (group) {
    const input = group.querySelector('input');
    input.addEventListener('input', function () { touch(input); });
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
        touch(input);
      });
    });
  });

  // Going back to the previous hole shouldn't record pars nobody looked at.
  form.addEventListener('submit', function (event) {
    if (event.submitter && event.submitter.value === 'prev') {
      form.querySelectorAll('input[data-default]').forEach(function (input) { input.value = ''; });
    }
  });
})();
