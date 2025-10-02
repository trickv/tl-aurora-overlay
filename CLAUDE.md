# Aurora Timelapse Overlay - Implementation Plan

## Overview
Add Kp index overlay to aurora borealis timelapse videos. Future versions will include Bz and solar wind speed from DSCOVR/ACE.

## Data Sources

### Current Implementation (Kp index)
- **Primary**: NOAA SWPC archive (1994+) via FTP/HTTPS
- **Alternative**: GFZ Potsdam API (kp.gfz-potsdam.de) - has data back to 1932, offers webservice API

### Future Extension (Bz & Solar Wind)
- **NASA OMNIWeb** - merged DSCOVR/ACE/WIND data with API access
- **NOAA SWPC Real-Time Solar Wind** - historical data since 1998

## Implementation Approach

### 1. Data Matching Strategy
- Kp is updated every 3 hours (8 values per day)
- Extract photo timestamp from EXIF → match to nearest 3-hour Kp window
- Cache daily/monthly Kp data to avoid repeated API calls
- For Bz/solar wind: 1-minute resolution available, match photo timestamp directly

### 2. Python Script Modifications (_tl_extract_timestamps.py)
- Add function to fetch Kp data for date range (first/last photo dates)
- Cache downloaded data locally (kp_cache.json or similar)
- Match each photo's DateTimeOriginal to appropriate Kp value
- Append Kp to overlay text in overlays.txt

### 3. Overlay Format
**Current**: `2025_10_02 12_34_56, 15.0, f/2.8, 2.8, 24mm, `

**With Kp**: `2025_10_02 12_34_56, 15.0, f/2.8, 24mm, Kp: 5.3`

**Future**: `... Kp: 5.3, Bz: -12.4 nT, SW: 450 km/s`

### 4. Code Structure
- Keep space weather fetching modular (separate function/class)
- Make it easy to add DSCOVR/ACE parameters later
- Handle offline/missing data gracefully (show "Kp: N/A" if unavailable)

## Current Script Behavior

### tl-overlaytext-make (bash)
1. Calls Python script to extract timestamps
2. Generates filter script (vf.txt) to work around ffmpeg command length limits
3. Creates output directory
4. Encodes H.264 video at 30fps with timestamp overlays
5. Names output: `time-lapse-<dir>-overlay-<date>.mp4`

### _tl_extract_timestamps.py (Python)
Extracts EXIF metadata from DSLR photos and creates:
1. **timestamps.txt** - FFmpeg concat file (each JPG + 0.033s duration)
2. **overlays.txt** - Text to overlay, containing:
   - DateTimeOriginal
   - ExposureTime
   - FNumber
   - ApertureValue
   - FocalLength
