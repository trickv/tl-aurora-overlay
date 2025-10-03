import os
import sys
import json
import urllib.request
from datetime import datetime
from PIL import Image
from PIL.ExifTags import TAGS

# ExposureTime
# FNumber
# ApertureValue
# FocalLength

def fetch_kp_data():
    """
    Fetch last 30 days of Kp index data from NOAA SWPC.
    Returns a dict mapping datetime to Kp value.
    """
    cache_file = 'kp_cache.json'

    # Try to load from cache first
    if os.path.exists(cache_file):
        try:
            with open(cache_file, 'r') as f:
                cache = json.load(f)
                # Check if cache is recent (less than 1 day old)
                cache_time = datetime.fromisoformat(cache.get('fetch_time', '2000-01-01'))
                if (datetime.now() - cache_time).days < 1:
                    print("Using cached Kp data")
                    return cache['data']
        except Exception as e:
            print(f"Cache read error: {e}")

    # Fetch fresh data
    print("Fetching Kp data from NOAA SWPC...")
    url = 'https://services.swpc.noaa.gov/text/daily-geomagnetic-indices.txt'

    try:
        with urllib.request.urlopen(url) as response:
            content = response.read().decode('utf-8')

        kp_data = {}
        lines = content.strip().split('\n')

        for line in lines:
            # Skip header and comment lines
            if line.startswith('#') or line.startswith(':') or 'Issued' in line or len(line.strip()) == 0:
                continue

            parts = line.split()
            if len(parts) >= 23:  # Need at least date + indices
                try:
                    year = int(parts[0])
                    month = int(parts[1])
                    day = int(parts[2])

                    # Planetary Kp indices are in the last 8 columns
                    # Format: YYYY MM DD [middle lat A + 8 K] [high lat A + 9 K] [planetary A + 8 Kp]
                    kp_values = parts[15:23]  # Extract the 8 planetary Kp values

                    # Each Kp value corresponds to a 3-hour window
                    for i, kp_str in enumerate(kp_values):
                        if kp_str == '-1':
                            continue  # Skip missing data

                        # Convert Kp (stored as integer 0-90) to actual Kp (0.0-9.0)
                        kp = int(kp_str) / 10.0

                        # Calculate the hour for this 3-hour window
                        hour = i * 3
                        dt = datetime(year, month, day, hour, 0, 0)
                        kp_data[dt.isoformat()] = kp

                except (ValueError, IndexError) as e:
                    continue  # Skip malformed lines

        # Cache the data
        cache = {
            'fetch_time': datetime.now().isoformat(),
            'data': kp_data
        }
        with open(cache_file, 'w') as f:
            json.dump(cache, f, indent=2)

        print(f"Fetched {len(kp_data)} Kp data points")
        return kp_data

    except Exception as e:
        print(f"Error fetching Kp data: {e}")
        return {}

def get_kp_for_timestamp(photo_datetime, kp_data):
    """
    Find the Kp value for the given photo timestamp.
    Matches to the nearest 3-hour Kp window, or falls back to most recent available.
    """
    if not kp_data:
        return "N/A"

    try:
        # Parse photo datetime (format: "2025:10:02 12:34:56")
        dt = datetime.strptime(photo_datetime, "%Y:%m:%d %H:%M:%S")

        # Round to nearest 3-hour window
        hour = (dt.hour // 3) * 3
        kp_dt = datetime(dt.year, dt.month, dt.day, hour, 0, 0)

        kp_value = kp_data.get(kp_dt.isoformat())
        if kp_value is not None:
            return f"{kp_value:.1f}"

        # Fallback: find the most recent Kp value before this timestamp
        photo_iso = kp_dt.isoformat()
        sorted_times = sorted(kp_data.keys())

        # Find the most recent available Kp before or at this time
        for kp_time in reversed(sorted_times):
            if kp_time <= photo_iso:
                kp_value = kp_data[kp_time]
                return f"{kp_value:.1f}*"  # Asterisk indicates fallback to most recent

        return "N/A"
    except Exception as e:
        print(f"Error matching Kp for timestamp {photo_datetime}: {e}")
        return "N/A"

def get_timestamp(filepath):
    img = Image.open(filepath)
    exif_data = img._getexif()
    data = ""
    datetime_original = None

    if exif_data:
        for tag, value in exif_data.items():
            tag_name = TAGS.get(tag)
            if tag_name == 'DateTimeOriginal':
                datetime_original = value
                data += str(value)
                data += ", "
            elif tag_name in ('ExposureTime', 'FNumber', 'ApertureValue', 'FocalLength'):
                data += str(value)
                data += ", "

    if len(data) > 0:
        return data, datetime_original

    # Fallback to filename format
    return os.path.splitext(os.path.basename(filepath))[0].split('_')[-1], None

def main(image_folder, output_file):
    i  = 0
    overlay_file = 'overlays.txt'

    # Fetch Kp data once at the start
    kp_data = fetch_kp_data()

    with open(output_file, 'w') as f, open(overlay_file, 'w') as overlay_f:
        for filename in sorted(os.listdir(image_folder)):
            i = i + 1
            if i > 100000000:
                print("ERR: max input pictures")
                sys.exit(0)
            if filename.endswith('.JPG'):
                filepath = os.path.join(image_folder, filename)
                timestamp, datetime_original = get_timestamp(filepath)

                # Get Kp value for this photo
                kp = get_kp_for_timestamp(datetime_original, kp_data) if datetime_original else "N/A"

                # Add Kp to the overlay text
                overlay_text = timestamp + f"Kp: {kp}"
                # Format: Keep colons in time, remove all separators from date
                # Example: "2025:10:01 21:41:08" -> "20251001 21\:41\:08"
                overlay_text = overlay_text.replace(":", "_")  # First replace all colons with underscores
                # Now restore colons in the time portion (HH_MM_SS -> HH:MM:SS)
                # The time is always after the first space
                parts = overlay_text.split(" ", 1)
                if len(parts) == 2:
                    date_part = parts[0].replace("_", "")  # Remove all underscores from date
                    time_part = parts[1].split(",")[0].replace("_", "\\:")  # Restore colons in time (escaped for ffmpeg)
                    remaining = parts[1].split(",", 1)[1] if "," in parts[1] else ""
                    overlay_text = f"{date_part} {time_part},{remaining}"

                f.write(f"file '{filepath}'\n")
                f.write(f"duration 0.033333333\n")  # 1/30 second per image
                #f.write(f"label '{timestamp}'\n")
                # Write to overlays.txt
                overlay_f.write(f"{overlay_text}\n")  # Write the timestamp + Kp for each image
                #f.write(f"file_packet_metadata timestamp='{timestamp}'\n")  # Add the timestamp as metadata

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: <script> <picture path>")
        sys.exit(42)
    image_folder = sys.argv[1]
    output_file = 'timestamps.txt'
    main(image_folder, output_file)
