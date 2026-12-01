import time
from safenet_client import SafeNetMonitor


def on_prediction(label, gsr):
    """Runs automatically in the background every time a new prediction arrives."""
    print(f"[SafeNet] Activity: {label} | GSR: {gsr:.2f}", flush=True)


def main():
    monitor = SafeNetMonitor()
    monitor.start(callback=on_prediction)

    print("Hello! My other project has started.")

    counter = 1
    try:
        while True:
            # Simulating your other project's main loop
            print(f"[Other Project] Hello #{counter} - doing other work...", flush=True)
            counter += 1
            time.sleep(2)
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        monitor.stop()
        print("Stopped cleanly.")


if __name__ == "__main__":
    main()