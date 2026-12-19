<?php
// Endpoint API standalone (PDO MySQL) untuk state Bot CS & Kasir ZonaNyaman.
// Tidak memakai fungsi global generik seperti h() agar aman dari bentrok redeclare.

declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');

$znCsCfgPath = __DIR__ . '/db_config.php';
if (!is_file($znCsCfgPath)) {
    http_response_code(500);
    echo json_encode(['ok' => false, 'error' => 'db_config.php belum dibuat']);
    exit;
}

$znCsCfg = require $znCsCfgPath;
$znCsExpectedKey = (string)($znCsCfg['api_key'] ?? '');

$znCsProvidedKey = '';
if (!empty($_SERVER['HTTP_X_BOT_API_KEY'])) {
    $znCsProvidedKey = trim((string)$_SERVER['HTTP_X_BOT_API_KEY']);
} elseif (!empty($_SERVER['HTTP_AUTHORIZATION'])) {
    $auth = trim((string)$_SERVER['HTTP_AUTHORIZATION']);
    if (stripos($auth, 'Bearer ') === 0) {
        $znCsProvidedKey = trim(substr($auth, 7));
    }
} elseif (function_exists('getallheaders')) {
    foreach (getallheaders() as $k => $v) {
        if (strcasecmp($k, 'X-Bot-Api-Key') === 0) {
            $znCsProvidedKey = trim((string)$v);
            break;
        }
    }
}

if ($znCsExpectedKey === '' || $znCsProvidedKey === '' || !hash_equals($znCsExpectedKey, $znCsProvidedKey)) {
    http_response_code(401);
    echo json_encode(['ok' => false, 'error' => 'Unauthorized']);
    exit;
}

try {
    $dsn = sprintf(
        'mysql:host=%s;dbname=%s;charset=%s',
        $znCsCfg['db_host'],
        $znCsCfg['db_name'],
        $znCsCfg['db_charset'] ?? 'utf8mb4'
    );
    $pdo = new PDO($dsn, (string)$znCsCfg['db_user'], (string)$znCsCfg['db_pass'], [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        PDO::ATTR_EMULATE_PREPARES => false,
    ]);
} catch (Throwable $e) {
    http_response_code(500);
    echo json_encode(['ok' => false, 'error' => 'DB connection failed']);
    exit;
}

$rawBody = file_get_contents('php://input');
$payload = [];
if (is_string($rawBody) && $rawBody !== '') {
    $decoded = json_decode($rawBody, true);
    if (is_array($decoded)) {
        $payload = $decoded;
    }
}

$action = trim((string)($_GET['action'] ?? ($payload['action'] ?? 'ping')));

$znCsRespond = static function (array $data, int $status = 200): void {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
};

try {
    switch ($action) {
        case 'ping':
            $znCsRespond(['ok' => true, 'service' => 'tgbot-cs-bridge', 'time' => time()]);
            break;

        case 'load_all':
            $botId = trim((string)($payload['bot_id'] ?? ''));
            if ($botId === '') {
                $znCsRespond(['ok' => false, 'error' => 'Invalid bot_id'], 400);
            }
            $stmt = $pdo->prepare('SELECT user_id, data_json FROM tgbot_cs_users WHERE bot_id = :bot_id');
            $stmt->execute([':bot_id' => $botId]);
            $users = [];
            foreach ($stmt->fetchAll() as $row) {
                $doc = json_decode((string)$row['data_json'], true);
                if (is_array($doc)) {
                    $doc['user_id'] = (int)$row['user_id'];
                    $users[] = $doc;
                }
            }
            $znCsRespond(['ok' => true, 'users' => $users]);
            break;

        case 'get_user':
            $botId = trim((string)($payload['bot_id'] ?? ''));
            $userId = (int)($payload['user_id'] ?? 0);
            if ($botId === '' || $userId === 0) {
                $znCsRespond(['ok' => false, 'error' => 'Invalid bot_id or user_id'], 400);
            }
            $stmt = $pdo->prepare(
                'SELECT data_json FROM tgbot_cs_users WHERE bot_id = :bot_id AND user_id = :user_id LIMIT 1'
            );
            $stmt->execute([':bot_id' => $botId, ':user_id' => $userId]);
            $row = $stmt->fetch();
            $doc = $row ? json_decode((string)$row['data_json'], true) : null;
            $znCsRespond(['ok' => true, 'user' => is_array($doc) ? $doc : null]);
            break;

        case 'upsert_user':
            $botId = trim((string)($payload['bot_id'] ?? ''));
            $userId = (int)($payload['user_id'] ?? 0);
            $dataObj = $payload['data'] ?? null;
            $updatedAt = (int)($payload['updated_at'] ?? time());
            if ($botId === '' || $userId === 0 || !is_array($dataObj)) {
                $znCsRespond(['ok' => false, 'error' => 'Invalid upsert payload'], 400);
            }
            $dataObj['user_id'] = $userId;
            $stmt = $pdo->prepare(
                'INSERT INTO tgbot_cs_users (bot_id, user_id, data_json, updated_at)
                 VALUES (:bot_id, :user_id, :data_json, :updated_at)
                 ON DUPLICATE KEY UPDATE
                    data_json = VALUES(data_json),
                    updated_at = VALUES(updated_at)'
            );
            $stmt->execute([
                ':bot_id' => $botId,
                ':user_id' => $userId,
                ':data_json' => json_encode($dataObj, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES),
                ':updated_at' => $updatedAt,
            ]);
            $znCsRespond(['ok' => true]);
            break;

        case 'bulk_upsert':
            $botId = trim((string)($payload['bot_id'] ?? ''));
            $users = is_array($payload['users'] ?? null) ? $payload['users'] : [];
            $updatedAt = (int)($payload['updated_at'] ?? time());
            if ($botId === '') {
                $znCsRespond(['ok' => false, 'error' => 'Invalid bot_id'], 400);
            }
            $pdo->beginTransaction();
            $stmt = $pdo->prepare(
                'INSERT INTO tgbot_cs_users (bot_id, user_id, data_json, updated_at)
                 VALUES (:bot_id, :user_id, :data_json, :updated_at)
                 ON DUPLICATE KEY UPDATE
                    data_json = VALUES(data_json),
                    updated_at = VALUES(updated_at)'
            );
            $count = 0;
            foreach ($users as $doc) {
                if (!is_array($doc) || !isset($doc['user_id'])) continue;
                $uid = (int)$doc['user_id'];
                if ($uid === 0) continue;
                $doc['user_id'] = $uid;
                $stmt->execute([
                    ':bot_id' => $botId,
                    ':user_id' => $uid,
                    ':data_json' => json_encode($doc, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES),
                    ':updated_at' => $updatedAt,
                ]);
                $count++;
            }
            $pdo->commit();
            $znCsRespond(['ok' => true, 'saved' => $count]);
            break;

        default:
            $znCsRespond(['ok' => false, 'error' => 'Unknown action'], 400);
    }
} catch (Throwable $e) {
    if ($pdo->inTransaction()) {
        $pdo->rollBack();
    }
    $znCsRespond(['ok' => false, 'error' => 'Server error'], 500);
}
