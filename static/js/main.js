document.addEventListener('DOMContentLoaded', function() {
    // Dark mode toggle
    const toggleBtn = document.getElementById('darkModeToggle');
    if (toggleBtn) {
        toggleBtn.addEventListener('click', () => {
            document.body.classList.toggle('dark-mode');
            localStorage.setItem('darkMode', document.body.classList.contains('dark-mode'));
        });
    }
    // Load preference
    if (localStorage.getItem('darkMode') === 'true') {
        document.body.classList.add('dark-mode');
    }

    // Auto-hide flash messages
    setTimeout(() => {
        document.querySelectorAll('.alert').forEach(el => el.remove());
    }, 5000);
});

// Render vital signs charts on patient_detail page (called inline)
function renderVitalCharts(labels, hrData, rrData, spo2Data, tempData, sbpData) {
    const ctx1 = document.getElementById('hrChart').getContext('2d');
    new Chart(ctx1, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Heart Rate (bpm)',
                data: hrData,
                borderColor: 'red',
                fill: false
            }]
        }
    });
    // Respiratory rate chart
    const ctx2 = document.getElementById('rrChart').getContext('2d');
    new Chart(ctx2, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Respiratory Rate',
                data: rrData,
                borderColor: 'blue',
                fill: false
            }]
        }
    });
    // SpO2 chart
    const ctx3 = document.getElementById('spo2Chart').getContext('2d');
    new Chart(ctx3, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'SpO2 (%)',
                data: spo2Data,
                borderColor: 'green',
                fill: false
            }]
        }
    });
    // Temperature chart
    const ctx4 = document.getElementById('tempChart').getContext('2d');
    new Chart(ctx4, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Temperature (°C)',
                data: tempData,
                borderColor: 'orange',
                fill: false
            }]
        }
    });
}