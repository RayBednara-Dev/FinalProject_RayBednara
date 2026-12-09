// Game setup page: add player rows and show each format's options when it's ticked.
(function () {
  const form = document.getElementById('game-form');
  if (!form) return;

  const rows = document.getElementById('player-rows');
  const template = document.getElementById('player-row-template');
  const total = form.querySelector('input[name="players-TOTAL_FORMS"]');
  const max = parseInt(form.querySelector('input[name="players-MAX_NUM_FORMS"]').value, 10);
  const addButton = document.getElementById('add-player');

  function updateAddButton() {
    addButton.disabled = parseInt(total.value, 10) >= max;
  }

  addButton.addEventListener('click', function () {
    const index = parseInt(total.value, 10);
    if (index >= max) return;
    const html = template.innerHTML.replace(/__prefix__/g, String(index));
    rows.insertAdjacentHTML('beforeend', html);
    total.value = index + 1;
    const input = rows.lastElementChild.querySelector('input[type="text"]');
    if (input) input.focus();
    updateAddButton();
  });
  updateAddButton();

  form.querySelectorAll('.format-toggle').forEach(function (box) {
    box.addEventListener('change', function () {
      const options = form.querySelector('.format-options[data-format="' + box.value + '"]');
      if (options) options.hidden = !box.checked;
    });
  });
})();
