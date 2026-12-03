from flask import current_app


def send_sms(phone, message):
    backend = current_app.config["SMS_BACKEND"]

    if backend == "console":
        print("\n" + "=" * 50)
        print(f"  SMS to {phone}")
        print(f"  {message}")
        print("=" * 50 + "\n")
        return

    raise NotImplementedError(f"SMS backend '{backend}' is not set up yet.")