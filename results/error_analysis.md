# Разбор ошибок (test)

| Метод | n | correct | invalid SQL | valid, но неверный результат |
|---|---|---|---|---|
| ruT5-base, файнтюн | 65 | 4 | 30 | 31 |
| Qwen zero-shot | 65 | 47 | 0 | 18 |
| Qwen 3-shot | 65 | 57 | 2 | 6 |
| Qwen 3-shot + self-consistency | 65 | 56 | 1 | 8 |
| Qwen 3-shot + repair | 65 | 58 | 0 | 7 |

## Невалидный SQL по типам ошибок

- **ruT5-base, файнтюн**: синтаксис — 21, нет такой колонки — 9
- **Qwen 3-shot**: другое — 1, нет такой колонки — 1
- **Qwen 3-shot + self-consistency**: другое — 1

## Парные сравнения

- **Qwen 3-shot vs Qwen 3-shot + self-consistency**: оба верны — 56, только первый — 1, только второй — 0, оба ошиблись — 8
- **Qwen 3-shot vs Qwen 3-shot + repair**: оба верны — 57, только первый — 0, только второй — 1, оба ошиблись — 7
- **Qwen zero-shot vs Qwen 3-shot**: оба верны — 44, только первый — 3, только второй — 13, оба ошиблись — 5
- **ruT5-base, файнтюн vs Qwen zero-shot**: оба верны — 4, только первый — 0, только второй — 43, оба ошиблись — 18

## Примеры ошибок (по методу)

### ruT5-base, файнтюн — 61 ошибок

- `ngpt_003` (easy): Сколько автобусных маршрутов?
  - pred: `SELECT COUNT(*) FROM routes WHERE route_id = r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.`
  - OperationalError: near "WHERE": syntax error
- `ngpt_013` (easy): Какой сайт указан у ГУП «Мосгортранс»?
  - pred: `SELECT COUNT(*) FROM calendar WHERE agencies a ON r.agency_name = 'ГУП Мосгортранс'`
  - OperationalError: near "a": syntax error
- `ngpt_014` (easy): Сколько всего остановок?
  - pred: `SELECT COUNT(*) FROM stops WHERE stop_name = 'ООО СТАРТРАНС'`
  - результат не совпал
- `ngpt_015` (easy): Сколько остановок с павильоном?
  - pred: `SELECT COUNT(*) FROM stops WHERE stop_name = 'ОАО СТАРТРАНС'`
  - результат не совпал
- `ngpt_021` (easy): Сколько остановок относится к ГУП «Московский Метрополитен»?
  - pred: `SELECT COUNT(*) FROM stops WHERE operator_name = 'ГУП Метрополитен'`
  - результат не совпал
- `ngpt_023` (easy): Сколько остановок обслуживает трамвай?
  - pred: `SELECT COUNT(*) FROM stops WHERE operator_name = 'Троллейбус'`
  - результат не совпал
- `ngpt_029` (easy): Сколько остановок с названием, начинающимся на «Метро»?
  - pred: `SELECT COUNT(*) FROM stops WHERE stop_name = 'Метро «Метро»'`
  - результат не совпал
- `ngpt_035` (easy): Сколько остановок с павильоном, но без предусмотренного подключения к электросети?
  - pred: `SELECT COUNT(*) FROM stops WHERE operator_name = 'Подключение запланировано'`
  - результат не совпал
- `ngpt_048` (easy): Какая самая поздняя дата окончания действия календарного сервиса?
  - pred: `SELECT COUNT(*) FROM calendar WHERE tuesday = 0`
  - результат не совпал
- `ngpt_051` (medium): Сколько рейсов у маршрута 1346?
  - pred: `SELECT a.agency_name FROM route_id WHERE r.route_id = r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.agency_n`
  - OperationalError: near "WHERE": syntax error
- `ngpt_052` (hard): Какой номер маршрута имеет больше всего рейсов?
  - pred: `SELECT route_id FROM route_id WHERE route_id = r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE `
  - OperationalError: near "WHERE": syntax error
- `ngpt_057` (easy): Сколько рейсов у сервиса 3181338?
  - pred: `SELECT COUNT(*) FROM trips WHERE r.route_id = r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r.route_id WHERE r`
  - OperationalError: near "WHERE": syntax error

### Qwen zero-shot — 18 ошибок

- `ngpt_013` (easy): Какой сайт указан у ГУП «Мосгортранс»?
  - pred: `SELECT agency_url FROM agencies WHERE agency_name = 'ГУП «Мосгортранс»'`
  - результат не совпал
- `ngpt_021` (easy): Сколько остановок относится к ГУП «Московский Метрополитен»?
  - pred: `SELECT COUNT(*) 
FROM stops 
WHERE stop_name IN (
    SELECT stop_name 
    FROM stops 
    WHERE transport_type LIKE '%Трамвай%' 
      AND has_pavilion = 1
)`
  - результат не совпал
- `ngpt_051` (medium): Сколько рейсов у маршрута 1346?
  - pred: `SELECT COUNT(*) FROM trips WHERE route_id = 1346`
  - результат не совпал
- `ngpt_052` (hard): Какой номер маршрута имеет больше всего рейсов?
  - pred: `SELECT route_id FROM trips GROUP BY route_id ORDER BY COUNT(*) DESC LIMIT 1`
  - результат не совпал
- `ngpt_062` (hard): Сколько рейсов у маршрутов ООО «СТАРТРАНС»?
  - pred: `SELECT COUNT(trip_id) AS trip_count
FROM trips
JOIN routes ON trips.route_id = routes.route_id
JOIN agencies ON routes.agency_code = agencies.agency_code
WHERE agencies.agency_name = 'ООО «СТАРТРАНС»'`
  - результат не совпал
- `ngpt_068` (medium): Сколько рейсов у сервисов, работающих каждый день недели?
  - pred: `SELECT COUNT(*) FROM (
    SELECT service_id 
    FROM calendar 
    WHERE monday = 1 AND tuesday = 1 AND wednesday = 1 AND thursday = 1 AND friday = 1 AND saturday = 1 AND sunday = 1
)`
  - результат не совпал
- `ngpt_069` (medium): Сколько рейсов у сервисов, которые не работают по выходным?
  - pred: `SELECT COUNT(*)
FROM trips
JOIN calendar ON trips.service_id = calendar.service_id
WHERE (monday + tuesday + wednesday + thursday + friday) > 0`
  - результат не совпал
- `ngpt_077` (medium): Сколько маршрутов у перевозчиков, у которых не указан сайт?
  - pred: `SELECT COUNT(*) FROM agencies WHERE agency_url IS NULL`
  - результат не совпал
- `metro_005` (easy): Сколько вагонов на Замоскворецкой линии?
  - pred: `SELECT carriages_count FROM lines WHERE line = 'Замоскворецкая'`
  - результат не совпал
- `metro_028` (medium): Какая станция имеет наибольший исходящий поток в 2025 году?
  - pred: `SELECT station_name FROM station_flow WHERE year = 2025 ORDER BY outgoing_passengers DESC LIMIT 1`
  - результат не совпал
- `metro_034` (easy): Сколько пассажиров вошло на станции Сокольнической линии в 2024 году?
  - pred: `SELECT SUM(incoming_passengers) AS total_incoming_passengers
FROM station_flow
WHERE station_name = 'Сокольническая' AND line = 'Сокольническая' AND year = 2024`
  - результат не совпал
- `metro_056` (hard): Сколько линий имели входящий поток больше 200 млн пассажиров в 2025 году?
  - pred: `SELECT COUNT(DISTINCT line) AS lines_with_high_incoming_flow
FROM station_flow
WHERE year = 2025 AND incoming_passengers > 20000000`
  - результат не совпал

### Qwen 3-shot — 8 ошибок

- `ngpt_023` (easy): Сколько остановок обслуживает трамвай?
  - pred: `SELECT COUNT(*) FROM stops WHERE transport_type = 'Трамвай'`
  - результат не совпал
- `metro_028` (medium): Какая станция имеет наибольший исходящий поток в 2025 году?
  - pred: `SELECT station_name FROM station_flow WHERE year = 2025 ORDER BY SUM(outgoing_passengers) DESC LIMIT 1`
  - OperationalError: misuse of aggregate: SUM()
- `metro_044` (hard): Сколько названий станций относятся к нескольким линиям?
  - pred: `SELECT station_name FROM station_flow GROUP BY station_name HAVING COUNT(DISTINCT line) > 1`
  - результат не совпал
- `metro_056` (hard): Сколько линий имели входящий поток больше 200 млн пассажиров в 2025 году?
  - pred: `SELECT COUNT(DISTINCT line) FROM station_flow WHERE year = 2025 GROUP BY line HAVING SUM(incoming_passengers) > 20000000`
  - результат не совпал
- `ridership_029` (medium): Какой вид транспорта отсутствует в 2025 году?
  - pred: `SELECT transport_type FROM monthly WHERE year < 2025 OR year > 2025`
  - результат не совпал
- `ridership_034` (medium): Какова доля метрополитена в общем пассажиропотоке 2025 года в процентах? Округлите до одного знака после запятой.
  - pred: `SELECT ROUND((SUM(CASE WHEN transport_type = 'Московский метрополитен' THEN passengers ELSE 0 END) / SUM(passengers)) * 100, 1) AS metro_percentage FROM monthly WHERE year = 2025`
  - результат не совпал
- `tariffs_038` (easy): Сколько тарифов действуют на пригородные электропоезда?
  - pred: `SELECT COUNT(DISTINCT tariff_id) FROM tariffs WHERE transport_type LIKE '%электропоезда%' AND transport_type LIKE '%пригород%'`
  - OperationalError: no such column: tariff_id
- `tariffs_055` (easy): Какой самый дорогой тариф для обучающихся? Назовите название и стоимость.
  - pred: `SELECT t.tariff_name, t.ticket_cost 
FROM tariffs t 
JOIN tariff_carriers c ON c.tariff_id = t.id 
WHERE c.carrier = 'Обучающие организации' 
ORDER BY t.ticket_cost DESC 
LIMIT 1`
  - результат не совпал

### Qwen 3-shot + self-consistency — 9 ошибок

- `ngpt_023` (easy): Сколько остановок обслуживает трамвай?
  - pred: `SELECT COUNT(*) FROM stops WHERE transport_type = 'Трамвай'`
  - результат не совпал
- `ngpt_035` (easy): Сколько остановок с павильоном, но без предусмотренного подключения к электросети?
  - pred: `SELECT COUNT(*) FROM stops WHERE has_pavilion = 1 AND electrification != 'Подключен'`
  - результат не совпал
- `metro_028` (medium): Какая станция имеет наибольший исходящий поток в 2025 году?
  - pred: `SELECT station_name FROM station_flow WHERE year = 2025 ORDER BY SUM(outgoing_passengers) DESC LIMIT 1`
  - OperationalError: misuse of aggregate: SUM()
- `metro_044` (hard): Сколько названий станций относятся к нескольким линиям?
  - pred: `SELECT station_name FROM station_flow GROUP BY station_name HAVING COUNT(DISTINCT line) > 1`
  - результат не совпал
- `metro_056` (hard): Сколько линий имели входящий поток больше 200 млн пассажиров в 2025 году?
  - pred: `SELECT COUNT(DISTINCT line) FROM station_flow WHERE year = 2025 GROUP BY line HAVING SUM(incoming_passengers) > 20000000`
  - результат не совпал
- `ridership_029` (medium): Какой вид транспорта отсутствует в 2025 году?
  - pred: `SELECT transport_type FROM monthly WHERE year = 2025 GROUP BY transport_type HAVING COUNT(transport_type) = 0`
  - результат не совпал
- `ridership_034` (medium): Какова доля метрополитена в общем пассажиропотоке 2025 года в процентах? Округлите до одного знака после запятой.
  - pred: `SELECT ROUND((SUM(CASE WHEN transport_type = 'Московский метрополитен' THEN passengers ELSE 0 END) / SUM(passengers)) * 100, 1) AS metro_percentage FROM monthly WHERE year = 2025`
  - результат не совпал
- `tariffs_038` (easy): Сколько тарифов действуют на пригородные электропоезда?
  - pred: `SELECT COUNT(*) FROM tariffs WHERE transport_type LIKE '%электропоезда%' AND transport_type LIKE '%пригород%'`
  - результат не совпал
- `tariffs_055` (easy): Какой самый дорогой тариф для обучающихся? Назовите название и стоимость.
  - pred: `SELECT t.tariff_name, t.ticket_cost FROM tariffs t JOIN tariff_carriers c ON c.tariff_id = t.id WHERE c.carrier = 'Обучающие заведения' ORDER BY t.ticket_cost DESC LIMIT 1`
  - результат не совпал

### Qwen 3-shot + repair — 7 ошибок

- `ngpt_023` (easy): Сколько остановок обслуживает трамвай?
  - pred: `SELECT COUNT(*) FROM stops WHERE transport_type = 'Трамвай'`
  - результат не совпал
- `metro_044` (hard): Сколько названий станций относятся к нескольким линиям?
  - pred: `SELECT station_name FROM station_flow GROUP BY station_name HAVING COUNT(DISTINCT line) > 1`
  - результат не совпал
- `metro_056` (hard): Сколько линий имели входящий поток больше 200 млн пассажиров в 2025 году?
  - pred: `SELECT COUNT(DISTINCT line) FROM station_flow WHERE year = 2025 GROUP BY line HAVING SUM(incoming_passengers) > 20000000`
  - результат не совпал
- `ridership_029` (medium): Какой вид транспорта отсутствует в 2025 году?
  - pred: `SELECT transport_type FROM monthly WHERE year < 2025 OR year > 2025`
  - результат не совпал
- `ridership_034` (medium): Какова доля метрополитена в общем пассажиропотоке 2025 года в процентах? Округлите до одного знака после запятой.
  - pred: `SELECT ROUND((SUM(CASE WHEN transport_type = 'Московский метрополитен' THEN passengers ELSE 0 END) / SUM(passengers)) * 100, 1) AS metro_percentage FROM monthly WHERE year = 2025`
  - результат не совпал
- `tariffs_038` (easy): Сколько тарифов действуют на пригородные электропоезда?
  - pred: `SELECT COUNT(DISTINCT id) FROM tariffs WHERE transport_type LIKE '%электропоезда%' AND transport_type LIKE '%пригород%'`
  - результат не совпал
- `tariffs_055` (easy): Какой самый дорогой тариф для обучающихся? Назовите название и стоимость.
  - pred: `SELECT t.tariff_name, t.ticket_cost 
FROM tariffs t 
JOIN tariff_carriers c ON c.tariff_id = t.id 
WHERE c.carrier LIKE '%обучающие организации%' 
ORDER BY t.ticket_cost DESC 
LIMIT 1`
  - результат не совпал
