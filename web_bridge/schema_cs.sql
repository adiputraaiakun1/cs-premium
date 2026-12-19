-- Schema MySQL opsional untuk Bot CS & Kasir ZonaNyaman (tanpa MongoDB)
-- Nama tabel memakai awalan tgbot_cs_ agar tidak bentrok dengan tabel web atau bot video.

CREATE TABLE IF NOT EXISTS tgbot_cs_users (
    bot_id VARCHAR(32) NOT NULL,
    user_id BIGINT NOT NULL,
    data_json LONGTEXT NOT NULL,
    updated_at BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (bot_id, user_id),
    INDEX idx_updated (bot_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
