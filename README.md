# TCDD Train Seat Finder (TCDD Bilet Bulucu)

*For Turkish instructions, please see `README_TR.md`. | Türkçe anlatım için `README_TR.md` dosyasını inceleyin.*

Finding available seats on TCDD (Turkish State Railways) trains can be challenging. This tool continuously checks the TCDD system for your desired route and date, and sends you an instant **Telegram** notification when an empty seat is found.

## Features

- **Automated Seat Checking:** Regularly checks the TCDD website on your behalf using a browser automation tool (Selenium).
- **Telegram Notifications:** Sends an instant message to your phone or computer via Telegram when a ticket matching your criteria is found.
- **Detailed Filtering:** You can specify departure and arrival stations, travel date, a specific departure hour, and even the targeted wagon type (e.g., only "business" or "economy" wagons).

## Installation

1. **Prerequisites:** Python 3.x and Google Chrome browser must be installed on your computer.
2. **Download the Project:**
   ```sh
   git clone https://github.com/siarsezer/TCDD-Bilet-Bulma-Alarm-
   cd TCDD-Bilet-Bulma-Alarm-
   ```
3. **Install Dependencies:**
   ```sh
   pip install -r requirements.txt
   ```

## Setting up Telegram Bot

To receive notifications, you need a Telegram bot:
1. Search for **BotFather** on Telegram and create a new bot using `/newbot`. Note down your **Bot Token**.
2. Send a direct message (e.g., "Hello") to your newly created bot.
3. Go to `https://api.telegram.org/bot<TOKEN>/getUpdates` in your browser (replacing `<TOKEN>` with your bot token) to find your account's **Chat ID** under the `chat` section.

## Configuration (config.py)

Before running the program, edit the `config.py` file with your specific details:

- `binis_istasyon_adi`, `inis_istasyon_adi`: Departure and arrival stations. (Find exact valid names in `stations.json`).
- `date`: Journey date (YYYY-MM-DD format, e.g., `"2026-07-16"`).
- `check_specific_hour`, `hour`: Set to `True` and enter an `hour` if you want to check a specific train. Set to `False` to check all trains on that date.
- `telegram_bot_token`, `telegram_chat_id`: The details you got from Telegram.
- `target_wagons`: Add wagon types here if you only want specific wagons (e.g., `["ekonomi", "business"]`). Leave empty (`[]`) to search across all wagon types.
- `headless_browser`: Determines if the browser window is hidden. Must be `False` (visible window) because TCDD asks for a security verification; see "Security Verification" below.
- `captcha_wait_seconds`: How long to wait for you to complete the security verification when it appears (default: 300).
- `failure_alert_threshold`: A Telegram warning is sent after this many consecutive failed checks (default: 3).
- `sleep_time`: Waiting time between checks in seconds. Please do not set this too low to prevent IP blocks (default: 60).

The settings are validated at startup; a past date, an unknown station name or a malformed hour is reported before the browser opens.

## Security Verification

The TCDD site may show a "verify you are human" (Cloudflare) box before searching. The program **does not solve it**. When it appears, you get a Telegram message and the program waits for you to complete it in the open Chrome window, then continues. If the time runs out, the check counts as failed and is retried on the next cycle.

## Notifications

- A notification is sent only once per train and wagon type; it is sent again if the seats disappear and reopen.
- A check that could not be completed is never reported as "no seats"; it is logged as `Sorgu BAŞARISIZ` and a screenshot of the failure is saved under `debug/`.

## Tests

```sh
pip install -r requirements-dev.txt
python -m pytest tests
```

## Usage

Once your configuration is ready, run the program:

```sh
python main.py
```

As long as the program is running, it will search for tickets on your behalf and notify you on Telegram the moment it finds one!

## Disclaimer

This tool is for educational purposes only and is not officially affiliated with TCDD. Please use it responsibly and avoid very short waiting times (`sleep_time`) to prevent overloading TCDD systems.
