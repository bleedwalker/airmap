const API_BASE = '/api';

function fmtTons(x) {
  if (x === null || x === undefined || Number.isNaN(Number(x))) return '—';
  return Number(x).toLocaleString('ru-RU', { maximumFractionDigits: 0 });
}

async function main() {
  const tbody = document.querySelector('#rankingTable tbody');
  const input = document.getElementById('filterInput');

  const res = await fetch(`${API_BASE}/regions`);
  const regions = await res.json();

  function render(filter) {
    tbody.innerHTML = '';
    const q = (filter || '').trim().toLowerCase();
    const rows = regions.filter(r => !q || r.region_name.toLowerCase().includes(q));

    for (const r of rows) {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>${r.rank_by_emissions}</td>
        <td><a href="/index.html#${r.region_code}">${r.region_name}</a></td>
        <td>${fmtTons(r.emissions_tons)}</td>
        <td>${Number(r.pollution_index).toFixed(1)}</td>
        <td>${r.dominant_pollutant} (${fmtTons(r.dominant_pollutant_tons)} т)</td>
        <td>${r.top_municipality} (${fmtTons(r.top_municipality_emissions_tons)} т)</td>
      `;
      tbody.appendChild(tr);
    }
  }

  render('');
  input.addEventListener('input', () => render(input.value));
}

main().catch(err => {
  console.error(err);
  const tbody = document.querySelector('#rankingTable tbody');
  if (tbody) tbody.innerHTML = '<tr><td colspan="6">Не удалось загрузить данные. Проверь, запущен ли бэкенд.</td></tr>';
});
