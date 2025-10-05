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
            if len(parts) >= 30:  # Need at least date + all indices
                try:
                    year = int(parts[0])
                    month = int(parts[1])
                    day = int(parts[2])

                    # Planetary Kp indices are in the last 8 columns
                    # Format: YYYY MM DD [middle lat A + 8 K] [high lat A + 9 K] [planetary A + 8 Kp]
                    kp_values = parts[22:30]  # Extract the 8 planetary Kp values (indices 22-29)

                    # Each Kp value corresponds to a 3-hour window
                    for i, kp_str in enumerate(kp_values):
                        if kp_str == '-1':
                            continue  # Skip missing data

                        # Kp values are already in decimal format (e.g., "5.33")
                        kp = float(kp_str)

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

def fetch_solar_wind_data():
    """
    Fetch solar wind data (Bz and speed) from NOAA SWPC.
    Returns two dicts: mag_data (Bz) and plasma_data (speed).
    Data has 1-minute resolution.
    """
    mag_cache_file = 'mag_cache.json'
    plasma_cache_file = 'plasma_cache.json'

    mag_data = {}
    plasma_data = {}

    # Try to load from cache first
    cache_valid = True
    if os.path.exists(mag_cache_file) and os.path.exists(plasma_cache_file):
        try:
            with open(mag_cache_file, 'r') as f:
                mag_cache = json.load(f)
                cache_time = datetime.fromisoformat(mag_cache.get('fetch_time', '2000-01-01'))
                if (datetime.now() - cache_time).days < 1:
                    mag_data = mag_cache['data']
                else:
                    cache_valid = False

            with open(plasma_cache_file, 'r') as f:
                plasma_cache = json.load(f)
                plasma_data = plasma_cache['data']

            if cache_valid:
                print("Using cached solar wind data")
                return mag_data, plasma_data
        except Exception as e:
            print(f"Cache read error: {e}")

    # Fetch fresh data
    print("Fetching solar wind data from NOAA SWPC...")

    # Fetch magnetic field data (Bz) - use 7-day data for historical coverage
    try:
        mag_url = 'https://services.swpc.noaa.gov/products/solar-wind/mag-7-day.json'
        with urllib.request.urlopen(mag_url) as response:
            mag_json = json.load(response)

        # First row is headers, rest is data
        headers = mag_json[0]
        bz_index = headers.index('bz_gsm')
        time_index = headers.index('time_tag')

        for row in mag_json[1:]:
            if len(row) > max(bz_index, time_index):
                timestamp = row[time_index]
                bz = row[bz_index]
                if timestamp and bz is not None:
                    mag_data[timestamp] = float(bz)

        # Cache the mag data
        with open(mag_cache_file, 'w') as f:
            json.dump({
                'fetch_time': datetime.now().isoformat(),
                'data': mag_data
            }, f, indent=2)

        print(f"Fetched {len(mag_data)} Bz data points")
    except Exception as e:
        print(f"Error fetching magnetic field data: {e}")

    # Fetch plasma data (speed) - use 7-day data for historical coverage
    try:
        plasma_url = 'https://services.swpc.noaa.gov/products/solar-wind/plasma-7-day.json'
        with urllib.request.urlopen(plasma_url) as response:
            plasma_json = json.load(response)

        # First row is headers, rest is data
        headers = plasma_json[0]
        speed_index = headers.index('speed')
        time_index = headers.index('time_tag')

        for row in plasma_json[1:]:
            if len(row) > max(speed_index, time_index):
                timestamp = row[time_index]
                speed = row[speed_index]
                if timestamp and speed is not None:
                    plasma_data[timestamp] = float(speed)

        # Cache the plasma data
        with open(plasma_cache_file, 'w') as f:
            json.dump({
                'fetch_time': datetime.now().isoformat(),
                'data': plasma_data
            }, f, indent=2)

        print(f"Fetched {len(plasma_data)} solar wind speed data points")
    except Exception as e:
        print(f"Error fetching plasma data: {e}")

    return mag_data, plasma_data

def get_solar_wind_for_timestamp(photo_datetime, mag_data, plasma_data):
    """
    Find Bz and solar wind speed for the given photo timestamp.
    Matches to nearest 1-minute data point.
    """
    if not photo_datetime:
        return "N/A", "N/A"

    try:
        # Parse photo datetime (format: "2025:10:02 12:34:56")
        dt = datetime.strptime(photo_datetime, "%Y:%m:%d %H:%M:%S")

        # Round to nearest minute
        from datetime import timedelta
        if dt.second >= 30:
            dt = dt.replace(second=0, microsecond=0) + timedelta(minutes=1)
        else:
            dt = dt.replace(second=0, microsecond=0)

        # Convert to format matching NOAA data: "2025-10-01 21:41:00.000"
        target_time = dt.strftime("%Y-%m-%d %H:%M:%S.000")

        # Try exact match first
        bz = mag_data.get(target_time)
        speed = plasma_data.get(target_time)

        # If no exact match, find nearest within 5 minutes (don't default to most recent)
        if bz is None or speed is None:
            sorted_mag_times = sorted(mag_data.keys())
            sorted_plasma_times = sorted(plasma_data.keys())

            if bz is None and sorted_mag_times:
                # Find closest time within 5 minutes
                for mag_time in sorted_mag_times:
                    if mag_time >= target_time:
                        # Check if within 5 minutes
                        time_diff = abs((datetime.strptime(mag_time, "%Y-%m-%d %H:%M:%S.%f") - dt).total_seconds())
                        if time_diff <= 300:  # 5 minutes
                            bz = mag_data[mag_time]
                        break

            if speed is None and sorted_plasma_times:
                for plasma_time in sorted_plasma_times:
                    if plasma_time >= target_time:
                        # Check if within 5 minutes
                        time_diff = abs((datetime.strptime(plasma_time, "%Y-%m-%d %H:%M:%S.%f") - dt).total_seconds())
                        if time_diff <= 300:  # 5 minutes
                            speed = plasma_data[plasma_time]
                        break

        bz_str = f"{bz:.1f}" if bz is not None else "NaN"
        speed_str = f"{speed:.0f}" if speed is not None else "NaN"

        return bz_str, speed_str

    except Exception as e:
        print(f"Error matching solar wind for timestamp {photo_datetime}: {e}")
        return "N/A", "N/A"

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
    datetime_original = None
    exposure_time = None
    fnumber = None
    focal_length = None
    iso = None

    if exif_data:
        for tag, value in exif_data.items():
            tag_name = TAGS.get(tag)
            if tag_name == 'DateTimeOriginal':
                datetime_original = value
            elif tag_name == 'ExposureTime':
                exposure_time = value
            elif tag_name == 'FNumber':
                fnumber = value
            elif tag_name == 'FocalLength':
                focal_length = value
            elif tag_name == 'ISOSpeedRatings':
                iso = value

    return datetime_original, exposure_time, fnumber, focal_length, iso

def main(image_folder, output_file):
    i  = 0
    overlay_file = 'overlays.txt'

    # Fetch space weather data once at the start
    kp_data = fetch_kp_data()
    mag_data, plasma_data = fetch_solar_wind_data()

    with open(output_file, 'w') as f, open(overlay_file, 'w') as overlay_f:
        for filename in sorted(os.listdir(image_folder)):
            i = i + 1
            if i > 100000000:
                print("ERR: max input pictures")
                sys.exit(0)
            if filename.endswith('.JPG'):
                filepath = os.path.join(image_folder, filename)
                datetime_original, exposure_time, fnumber, focal_length, iso = get_timestamp(filepath)

                # Get space weather data for this photo
                kp = get_kp_for_timestamp(datetime_original, kp_data) if datetime_original else "N/A"
                bz, speed = get_solar_wind_for_timestamp(datetime_original, mag_data, plasma_data)

                # Format timestamp: "2025:10:01 21:41:08" -> "20251001 21\:41\:08"
                if datetime_original:
                    dt_parts = datetime_original.split()
                    if len(dt_parts) == 2:
                        date_clean = dt_parts[0].replace(":", "")
                        time_escaped = dt_parts[1].replace(":", "\\:")
                        timestamp_str = f"{date_clean} {time_escaped}"
                    else:
                        timestamp_str = datetime_original.replace(":", "\\:")
                else:
                    timestamp_str = "Unknown"

                # Line 1: Timestamp, Kp, Bz, and solar wind speed
                line1 = f"{timestamp_str}  Kp\\: {kp}  Bz\\: {bz}nT  SW\\: {speed}km/s"

                # Line 2: Camera settings (abbreviated)
                settings = []
                if exposure_time:
                    settings.append(f"{exposure_time}s")
                if fnumber:
                    settings.append(f"f/{fnumber}")
                if focal_length:
                    settings.append(f"{focal_length}mm")
                if iso:
                    settings.append(f"ISO{iso}")

                line2 = "  ".join(settings) if settings else ""

                # Combine both lines
                overlay_text = f"{line1}|{line2}"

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
