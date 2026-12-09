// Refresh the leaderboards every 30 seconds while a game is being played, so
// everyone watching the game page sees scores entered on other phones.
(function () {
  const box = document.getElementById('leaderboards');
  if (!box || !box.dataset.refreshUrl) return;

  async function refresh() {
    if (document.hidden) return;
    try {
      const response = await fetch(box.dataset.refreshUrl, { headers: { 'X-Requested-With': 'fetch' } });
      if (!response.ok) return;
      // Keep any "Hole by hole" sections the reader has opened.
      const open = [...box.querySelectorAll('details')].map((details) => details.open);
      box.innerHTML = await response.text();
      box.querySelectorAll('details').forEach((details, index) => {
        if (open[index]) details.open = true;
      });
    } catch (error) {
      // Offline on the course: keep showing the last leaderboard.
    }
  }

  setInterval(refresh, 30000);
})();
