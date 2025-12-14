// Функция для форматирования относительного времени
function formatRelativeTime(dateString) {
    const date = new Date(dateString);
    const now = new Date();
    const diffMs = now - date;
    const diffSecs = Math.floor(diffMs / 1000);
    const diffMins = Math.floor(diffSecs / 60);
    const diffHours = Math.floor(diffMins / 60);
    const diffDays = Math.floor(diffHours / 24);

    if (diffSecs < 60) {
        return 'только что';
    } else if (diffMins < 60) {
        return `${diffMins} мин. назад`;
    } else if (diffHours < 24) {
        return `${diffHours} ч. назад`;
    } else if (diffDays === 1) {
        return 'вчера';
    } else if (diffDays < 7) {
        return `${diffDays} дн. назад`;
    } else {
        // Для старых дат показываем абсолютное время
        return date.toLocaleDateString('ru-RU', {
            day: '2-digit',
            month: '2-digit',
            year: 'numeric'
        });
    }
}

// Обновляем все временные метки на странице
function updateTimeDisplays() {
    const timeDisplays = document.querySelectorAll('.post-time');

    timeDisplays.forEach(element => {
        const timestamp = element.getAttribute('data-timestamp');
        if (timestamp) {
            const relativeTime = formatRelativeTime(timestamp);
            element.textContent = relativeTime;

            // Добавляем title с полным временем для удобства
            const fullTime = new Date(timestamp).toLocaleString('ru-RU', {
                day: '2-digit',
                month: '2-digit',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            });
            element.setAttribute('title', fullTime);
        }
    });
}

// Инициализация при загрузке страницы
document.addEventListener('DOMContentLoaded', function() {
    updateTimeDisplays();

    // Обновляем время каждую минуту
    setInterval(updateTimeDisplays, 60000);
});

// Экспорт для использования в других модулях
if (typeof module !== 'undefined' && module.exports) {
    module.exports = { formatRelativeTime, updateTimeDisplays };
}