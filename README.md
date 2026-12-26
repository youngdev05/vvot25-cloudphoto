# Фотоархив · vvot25

[Открыть фотоархив](https://photos.vvot25.itiscl.ru/) · ВвОТ, домашнее задание № 1

`cloudphoto` управляет альбомами в Yandex Object Storage и публикует статический сайт в том же бакете. HTTP-запросы обслуживает сам Object Storage. DNS указывает на endpoint хостинга, а сертификат подключён к бакету.

## Сборка и проверка

Нужны Linux x86_64, Python 3.10+ с модулями venv и pip, локаль UTF-8. В корне репозитория выполните

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 build.py
export PATH="$PWD/dist:$PATH"
python3 -m unittest discover -s tests -v
```

Сборка создаёт исполняемый Python-архив `dist/cloudphoto`. Для запуска нужна активная среда с boto3. Во время разработки из корня можно запускать `./cloudphoto`. Модульные тесты используют хранилище в памяти и не требуют облачных ключей.

## Развёртывание сайта

Нужны Terraform от 1.6, настроенный YC CLI, права на создание бакета, сервисного аккаунта и его ключа, управление доступом к бакету и записью в DNS, а также доступ к сертификату. Зона уже должна быть делегирована. Подставьте параметры своего каталога. Здесь приведён пример для vvot25.

```bash
export YC_TOKEN="$(yc iam create-token)"
export TF_VAR_folder_id="$(yc config get folder-id)"
export TF_VAR_domain=vvot25.itiscl.ru
export TF_VAR_bucket_name="photos.$TF_VAR_domain"
export TF_VAR_dns_zone_id="$(yc dns zone get --name vvot25 --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
export TF_VAR_cert_id='<ID выпущенного сертификата>'
```

| Переменная Terraform | Назначение |
|---|---|
| `folder_id` | Каталог Yandex Cloud |
| `domain` | Базовая зона студента |
| `bucket_name` | Полное доменное имя сайта, оно же `BUCKET` |
| `dns_zone_id` | ID зоны. Можно также передать FQDN сайта из условия, тогда провайдер ищет зону по её имени, например `vvot25` |
| `cert_id` | Сертификат для `vvot25.itiscl.ru` и `*.vvot25.itiscl.ru` со статусом `ISSUED` |

Если сертификата ещё нет, его можно создать отдельной конфигурацией. Для неё нужен именно ID зоны. Если сертификат уже выпущен, пропустите этот блок.

```bash
terraform -chdir=certificate init
terraform -chdir=certificate apply
export TF_VAR_cert_id="$(terraform -chdir=certificate output -raw cert_id)"
yc certificate-manager certificate get --id "$TF_VAR_cert_id"
```

Дождитесь статуса `ISSUED`. Сохраните CNAME подтверждения домена для продления сертификата. Основная конфигурация из корня создаёт бакет с HTTPS, запись CNAME, сервисный аккаунт с ролью `storage.admin` в пределах бакета и его статический ключ. Для предварительного запуска без HTTPS допускается пустой `cert_id`, затем нужно повторно применить конфигурацию с ID.

```bash
terraform init
terraform validate
terraform plan
terraform apply
export BUCKET="$(terraform output -raw bucket)"
export AWS_ACCESS_KEY_ID="$(terraform output -raw key_id)"
export AWS_SECRET_ACCESS_KEY="$(terraform output -raw key_secret)"
cloudphoto mksite
curl -fsS "https://$BUCKET/"
```

Terraform читает `YC_TOKEN`. Для самой программы нужны только три непустые переменные из последних трёх команд `export`. Файла настроек программы нет. Регион `ru-central1` и адрес `https://storage.yandexcloud.net` заданы в `cloudphoto_src/cli.py`. Состояние Terraform содержит секретный ключ. Храните его локально с ограниченным доступом и не добавляйте в Git. Изменения DNS и HTTPS могут вступить в силу с задержкой.

## Пример работы

Подготовьте каталог `Набор` с файлами JPEG. Пример удаления рассчитан на наличие в нём файла `Земля.jpg`.

```bash
cloudphoto list
cloudphoto upload --album "Космос" --path "Набор"
cloudphoto list --album "Космос"
cloudphoto mksite
mkdir -p "Скачано"
cloudphoto download --album "Космос" --path "Скачано"
cloudphoto delete --album "Космос" --photo "Земля.jpg"
cloudphoto mksite
cloudphoto delete --album "Космос"
cloudphoto mksite
```

* `list` выводит по одному имени на строку. С параметром `--album` выводятся исходные имена файлов. У пустого списка нет вывода.
* `upload` берёт только обычные файлы с расширениями .jpg и .jpeg в любом регистре из верхнего уровня каталога. Альбом создаётся при первой загрузке. Совпадающие имена заменяются.
* `download` сохраняет весь альбом в существующий каталог. Замена локального файла происходит после успешного скачивания. Обе команды без `--path` работают с текущим каталогом.
* `delete` с `--photo` оставляет сам альбом, даже после удаления последнего снимка. Без этого параметра удаляется весь альбом.
* `mksite` настраивает хостинг, открывает чтение фотографий и страниц через ACL `public-read`, пересобирает сайт и убирает устаревшие страницы. Terraform также включает анонимное чтение объектов на уровне бакета. Листинг бакета и чтение конфигурации для анонимных посетителей закрыты. Используйте отдельный бакет только для общедоступных материалов. После изменений запускайте `mksite` повторно.

Данные идут в stdout. Ошибки идут в stderr с кодом выхода 1. Успешный запуск возвращает 0.

## Как устроен бакет

| Ключ | Содержание |
|---|---|
| `albums/<id>/.album` | Пустой служебный объект, признак существования альбома |
| `albums/<id>/<имя файла>` | Фотография с исходным именем |
| `index.html`, `error.html`, `album1.html` … | Страницы сайта в корне |

`<id>` получается из байтов UTF-8 названия альбома с помощью Base64URL без завершающих знаков `=`. Это обратимое кодирование даёт один компонент ключа даже для названий с пробелами, кириллицей или точками. Символ `/` в имени альбома или файла запрещён. Разные альбомы имеют разные префиксы, поэтому одинаковые имена фотографий независимы. Маркер отличает пустой альбом от отсутствующего. Его имя не подходит под расширения фотографий.

Имена сортируются после декодирования по байтам UTF-8 с учётом регистра. Номера страниц назначаются заново с единицы и не участвуют в ключах фотографий. Для ссылок на снимки применяется процентное кодирование URL, а для текста и атрибутов HTML — экранирование. Для показа фотографий используются Galleria и jQuery из шаблона задания.

Демонстрационные снимки NASA на Wikimedia Commons · [Восход Земли](https://commons.wikimedia.org/wiki/File:NASA-Apollo8-Dec24-Earthrise.jpg), [Земля](https://commons.wikimedia.org/wiki/File:The_Earth_seen_from_Apollo_17.jpg), [Базз Олдрин на Луне](https://commons.wikimedia.org/wiki/File:Aldrin_Apollo_11_original.jpg).
