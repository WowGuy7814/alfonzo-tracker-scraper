#!/usr/bin/env python3
"""
YeTracker Archiver - Download songs from specific eras
"""

import os
import sys
import requests
import re
from tqdm import tqdm
import csv
import time
from concurrent.futures import ThreadPoolExecutor
import threading

# All available eras (Updated from YeTracker)
ERAS = [
    'Before The College Dropout',
    'The College Dropout',
    'Late Registration',
    'Graduation',
    '808s & Heartbreak',
    'Good Ass Job',
    'My Beautiful Dark Twisted Fantasy',
    'Watch The Throne',
    'Cruel Summer',
    'Thank God For Drugs',
    'Yeezus',
    'Cruel Winter [V1]',
    'Yeezus 2',
    'So Help Me God',
    'SWISH',
    'The Life Of Pablo',
    'Cruel Winter [V2]',
    'Turbo Grafx 16',
    'LOVE EVERYONE',
    'ye',
    'KIDS SEE GHOSTS',
    'Good Ass Job (2018)',
    'Yandhi [V1]',
    'Yandhi [V2]',
    'JESUS IS KING',
    "God's Country",
    'JESUS IS KING: The Dr. Dre Version',
    'DONDA [V1]',
    'DONDA [V2]',
    'DONDA [V3]',
    'Donda 2',
    'WAR',
    'YEBU',
    'Bad Bitch Playbook',
    'VULTURES 1',
    'VULTURES 2',
    'VULTURES 3',
    'BULLY',
    'CUCK',
    'DONDA 2 (2025)',
    'Ongoing'
]


def fetch_google_sheet_tabs(sheet_id):
    """Fetch all tabs from a Google Sheet as CSV files"""
    print("\n📡 Fetching latest data from Google Sheets...")
    
    os.makedirs('tracker-tabs', exist_ok=True)
    
    tab_names = ['Unreleased', 'Released', 'Best Of', 'Special']
    downloaded_files = []
    
    for tab_name in tab_names:
        try:
            url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={tab_name}"
            print(f"  📥 Fetching: {tab_name}...")
            response = requests.get(url, timeout=30)
            
            if response.status_code == 200:
                filename = f"{tab_name.lower().replace(' ', '_')}.tsv"
                filepath = os.path.join('tracker-tabs', filename)
                
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(response.text)
                
                downloaded_files.append(filename)
                print(f"  ✅ Saved: {filename}")
            else:
                print(f"  ⚠️  Tab '{tab_name}' not found or unavailable")
        except Exception as e:
            print(f"  ❌ Error fetching {tab_name}: {e}")
    
    if not downloaded_files:
        print("\n⚠️  Warning: No tabs could be downloaded!")
    
    return downloaded_files


def parse_tsv_file(tsv_path, target_era, silent=False):
    """Parse TSV file and extract songs for a specific era"""
    if not silent:
        print(f"\n📖 Reading TSV file: {tsv_path}")
        print(f"🎯 Looking for era: {target_era}")
    
    songs = []
    
    try:
        with open(tsv_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f, delimiter='\t')
            lines = list(reader)
        
        if not silent:
            print(f"📄 Total lines in file: {len(lines)}")
        
        for parts in lines:
            if not parts or not parts[0]:
                continue

            print(parts) 
            
            parts = [p.strip() for p in parts]
            first_col = parts[0]
            
            normalized_col = re.sub(r'\s+', ' ', first_col.strip().lower())
            normalized_target = re.sub(r'\s+', ' ', target_era.strip().lower())

            if normalized_col == normalized_target and len(parts) > 1:
                if not silent:
                    print(f"  ✓ Found song with era: {first_col}")
                
                song_name = parts[1] if len(parts) > 1 else "Unknown"
                
                links = []
                for col in parts:
                    if 'pillows.su/f/' in col or 'files.yetracker.org/f/' in col:
                        for line in col.split('\n'):
                            line = line.strip()
                            if 'pillows.su/f/' in line or 'files.yetracker.org/f/' in line:
                                if line.startswith('http'):
                                    links.append(line)
                                else:
                                    match = re.search(r'https://(pillows\.su|files\.yetracker\.org)/f/[^\s\)"]+', line)
                                    if match:
                                        links.append(match.group(0))
                
                if links:
                    songs.append({'name': song_name, 'links': links})
                    if not silent:
                        print(f"    → {song_name} ({len(links)} link(s))")
    
    except Exception as e:
        if not silent:
            print(f"❌ Error reading file: {e}")
        return []
    
    if not silent:
        print(f"\n📊 Found {len(songs)} song(s) for {target_era}")
    
    return songs


def probe_url(api_url, timeout=4):
    """Quick HEAD check - returns (is_alive, filename_if_known)"""
    try:
        response = requests.head(api_url, timeout=timeout)
        if response.status_code == 200:
            cd = response.headers.get('content-disposition')
            if cd:
                matches = re.findall('filename="?(.+)"?', cd)
                if matches:
                    return True, matches[0].strip('"')
            return True, None
    except:
        pass
    return False, None


def download_file(url, output_folder, max_retries=3):
    """Download a file, probing both sources first to pick the fastest working one"""
    if '/f/' not in url:
        return False

    file_id = url.split('/f/')[-1].strip()

    candidate_urls = [
        f'https://api.pillows.su/api/download/{file_id}',
        f'https://files.yetracker.org/f/{file_id}',
    ]

    # Quick probe both URLs to find which one actually has the file
    working_url = None
    for api_url in candidate_urls:
        alive, filename = probe_url(api_url)
        if alive:
            if filename:
                filepath = os.path.join(output_folder, filename)
                if os.path.exists(filepath):
                    return True
            working_url = api_url
            break

    # If neither responded to HEAD, try both anyway during download
    api_urls = [working_url] if working_url else candidate_urls

    for api_url in api_urls:
        for attempt in range(max_retries):
            try:
                response = requests.get(api_url, stream=True, timeout=120)

                if response.status_code != 200:
                    if attempt < max_retries - 1:
                        time.sleep(5)
                        continue
                    break

                filename = None
                cd = response.headers.get('content-disposition')
                if cd:
                    matches = re.findall('filename="?(.+)"?', cd)
                    if matches:
                        filename = matches[0].strip('"')

                if not filename:
                    filename = f"download_{file_id}.mp3"

                filepath = os.path.join(output_folder, filename)

                if os.path.exists(filepath):
                    return True

                with open(filepath, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)

                return True

            except:
                if attempt < max_retries - 1:
                    time.sleep(5)
                else:
                    break

    return False


def download_songs_parallel(songs, output_folder, stats_dict, failed_list, selected_era, max_workers=3):
    """Download songs in parallel"""
    download_tasks = []
    for song in songs:
        for link in song['links']:
            download_tasks.append({
                'song_name': song['name'],
                'link': link,
                'output_folder': output_folder,
                'era': selected_era
            })
    
    if not download_tasks:
        return
    
    print(f"\n⚡ Downloading {len(download_tasks)} files using {max_workers} parallel workers\n")
    
    print_lock = threading.Lock()
    completed = [0]
    
    def download_task(task):
        result = download_file(task['link'], task['output_folder'])
        
        with print_lock:
            completed[0] += 1
            progress = f"[{completed[0]}/{len(download_tasks)}]"
            
            if result:
                stats_dict['successful'] += 1
                print(f"✅ {progress} {task['song_name']}")
            else:
                stats_dict['failed'] += 1
                failed_list.append(task)
                print(f"❌ {progress} {task['song_name']} - FAILED")
        
        return result
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        list(executor.map(download_task, download_tasks))


def check_for_pause():
    """Check if pause file exists"""
    return os.path.exists('PAUSE.txt')


def create_pause_instructions():
    """Display pause instructions"""
    print("\n" + "="*60)
    print("⏸️  PAUSE FEATURE ENABLED")
    print("="*60)
    print("To pause downloads at any time:")
    print("  1. Create a file named 'PAUSE.txt' in this folder")
    print("  2. The archiver will pause after the current download")
    print("  3. Delete 'PAUSE.txt' to resume")
    print("="*60 + "\n")


def check_if_file_exists(link, folder_path):
    """Check if file exists by comparing with actual files in folder"""
    if not os.path.exists(folder_path):
        return False
    
    if '/f/' not in link:
        return False
    
    file_id = link.split('/f/')[-1].strip()
    
    try:
        existing_files = os.listdir(folder_path)
        
        # First check: Does any file contain the file_id?
        for existing_file in existing_files:
            if file_id.lower() in existing_file.lower():
                return True
        
        # Second check: Try to get actual filename from server
        # But use a quick timeout to avoid hanging
        try:
            # Normalize to pillows.su API regardless of source domain
            api_url = f'https://api.pillows.su/api/download/{file_id}'
            response = requests.head(api_url, timeout=5)  # Reduced timeout
            
            if response.status_code == 200:
                cd = response.headers.get('content-disposition')
                if cd:
                    matches = re.findall('filename="?(.+)"?', cd)
                    if matches:
                        filename = matches[0].strip('"')
                        # Check if this exact filename exists
                        if filename in existing_files:
                            return True
                        # Check if any file has similar name (without extension differences)
                        base_name = os.path.splitext(filename)[0].lower()
                        for existing_file in existing_files:
                            existing_base = os.path.splitext(existing_file)[0].lower()
                            if base_name == existing_base:
                                return True
        except requests.exceptions.Timeout:
            # If timeout, assume file exists if folder has files
            # This prevents false negatives from slow servers
            return len(existing_files) > 0
        except:
            pass
        
        return False
    except:
        return False


def check_missing_songs(tsv_path, section_name, eras_to_check):
    """Check which songs are missing from existing folders"""
    print("\n🔍 Checking for missing songs in existing folders...")
    
    use_quick_check = input("⚡ Use quick check (assumes complete if folder exists)? (y/n): ").strip().lower()
    
    if use_quick_check == 'y':
        print("📝 Using quick check mode - checking folder existence only\n")
    else:
        print("⏳ Using thorough check - this may take a moment...\n")
    
    missing_report = {}
    
    for era in eras_to_check:
        folder_name = f"{era}_{section_name}".replace(':', '-').replace('/', '-')
        songs = parse_tsv_file(tsv_path, era, silent=True)
        
        if not songs:
            continue
        
        if not os.path.exists(folder_name):
            # Folder doesn't exist - all songs missing
            total_files = sum(len(song['links']) for song in songs)
            missing_report[era] = {
                'folder_exists': False,
                'total_files': total_files,
                'missing_files': total_files,
                'songs': songs,
                'missing_details': [(song['name'], link) for song in songs for link in song['links']]
            }
            print(f"  ❌ {era}: Folder not found - {total_files} files needed")
        elif use_quick_check == 'y':
            # Quick mode: folder exists = complete
            total_files = sum(len(song['links']) for song in songs)
            file_count = len([f for f in os.listdir(folder_name) if os.path.isfile(os.path.join(folder_name, f))])
            print(f"  ✅ {era}: Folder exists ({file_count} files)")
        else:
            # Thorough mode: check each file
            total_files = 0
            missing_count = 0
            missing_details = []
            
            for song in songs:
                for link in song['links']:
                    total_files += 1
                    if not check_if_file_exists(link, folder_name):
                        missing_count += 1
                        missing_details.append((song['name'], link))
            
            existing_count = total_files - missing_count
            
            if missing_count > 0:
                missing_report[era] = {
                    'folder_exists': True,
                    'total_files': total_files,
                    'missing_files': missing_count,
                    'songs': songs,
                    'missing_details': missing_details
                }
                print(f"  ⚠️  {era}: {missing_count}/{total_files} files missing ({existing_count} existing)")
            else:
                print(f"  ✅ {era}: Complete ({existing_count}/{total_files} files)")
    
    return missing_report


def save_failed_log(failed_downloads, section_name):
    """Save failed downloads to a simple text file"""
    if not failed_downloads:
        return None
    
    log_filename = f"FAILED_{section_name}_{int(time.time())}.txt"
    
    try:
        with open(log_filename, 'w', encoding='utf-8') as f:
            f.write("FAILED DOWNLOADS\n")
            f.write("=" * 60 + "\n\n")
            f.write(f"Total Failed: {len(failed_downloads)}\n")
            f.write(f"Section: {section_name}\n")
            f.write(f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            f.write("=" * 60 + "\n\n")
            
            for failed in failed_downloads:
                f.write(f"Era: {failed['era']}\n")
                f.write(f"Song: {failed['song_name']}\n")
                f.write(f"Link: {failed['link']}\n")
                f.write(f"Folder: {failed['output_folder']}\n")
                f.write("-" * 60 + "\n\n")
        
        print(f"\n📝 Failed downloads saved to: {log_filename}")
        return log_filename
    except Exception as e:
        print(f"\n⚠️  Could not save failed log: {e}")
        return None


def retry_from_failed_log(log_file, parallel_mode=False):
    """Retry downloads from a FAILED_*.txt log file"""
    print(f"\n📖 Reading failed downloads from: {log_file}")
    
    failed_downloads = []
    
    try:
        with open(log_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        current_failed = {}
        for line in lines:
            line = line.strip()
            if line.startswith("Era: "):
                current_failed['era'] = line.replace("Era: ", "")
            elif line.startswith("Song: "):
                current_failed['song_name'] = line.replace("Song: ", "")
            elif line.startswith("Link: "):
                current_failed['link'] = line.replace("Link: ", "")
            elif line.startswith("Folder: "):
                current_failed['output_folder'] = line.replace("Folder: ", "")
                # Complete entry, add it
                if all(k in current_failed for k in ['era', 'song_name', 'link', 'output_folder']):
                    failed_downloads.append(current_failed.copy())
                    current_failed = {}
        
        print(f"✅ Found {len(failed_downloads)} failed downloads to retry\n")
        
        if not failed_downloads:
            print("No failed downloads found in log.")
            return
        
        # Show summary
        eras_affected = set(f['era'] for f in failed_downloads)
        print(f"Eras affected: {', '.join(eras_affected)}\n")
        
        proceed = input(f"⬇️  Retry downloading {len(failed_downloads)} files? (y/n): ").strip().lower()
        if proceed != 'y':
            print("Cancelled.")
            return
        
        print(f"\n{'=' * 60}")
        print("Retrying failed downloads...")
        print('=' * 60)
        
        overall_stats = {'total_downloads': 0, 'successful': 0, 'failed': 0}
        still_failed = []
        
        if parallel_mode:
            # Group by era for parallel download
            by_era = {}
            for failed in failed_downloads:
                era = failed['era']
                if era not in by_era:
                    by_era[era] = []
                by_era[era].append(failed)
            
            for era, era_failed in by_era.items():
                print(f"\n📀 {era}: Retrying {len(era_failed)} files")
                
                # Convert to songs format
                songs = []
                for f in era_failed:
                    songs.append({'name': f['song_name'], 'links': [f['link']]})
                
                download_songs_parallel(songs, era_failed[0]['output_folder'], overall_stats, still_failed, era, max_workers=3)
        else:
            for i, failed in enumerate(failed_downloads, 1):
                print(f"\n[{i}/{len(failed_downloads)}] 🔄 {failed['song_name']} ({failed['era']})")
                
                overall_stats['total_downloads'] += 1
                result = download_file(failed['link'], failed['output_folder'])
                
                if result:
                    overall_stats['successful'] += 1
                    print(f"  ✅ Success!")
                else:
                    overall_stats['failed'] += 1
                    still_failed.append(failed)
                    print(f"  ❌ Still failed")
        
        print(f"\n{'=' * 60}")
        print(f"✅ RETRY COMPLETE!")
        print(f"{'=' * 60}")
        print(f"📊 Statistics:")
        print(f"   Total attempted: {overall_stats['total_downloads']}")
        print(f"   ✅ Now successful: {overall_stats['successful']}")
        print(f"   ❌ Still failed: {overall_stats['failed']}")
        print('=' * 60)
        
        # Save still failed if any
        if still_failed:
            new_log = save_failed_log(still_failed, "retry")
            print(f"\n⚠️  {len(still_failed)} files still failed.")
            print(f"Run: python3 main.py --retry {new_log}")
        else:
            print(f"\n🎉 All files successfully downloaded!")
            # Delete the old log file
            try:
                os.remove(log_file)
                print(f"✅ Deleted old failed log: {log_file}")
            except:
                pass
        
    except Exception as e:
        print(f"❌ Error reading failed log: {e}")
        import traceback
        traceback.print_exc()


def save_missing_log(missing_report, section_name):
    """Save a log of all missing songs"""
    if not missing_report:
        return
    
    log_filename = f"missing_songs_{section_name}_{int(time.time())}.txt"
    
    try:
        with open(log_filename, 'w', encoding='utf-8') as f:
            f.write("=" * 60 + "\n")
            f.write("MISSING SONGS REPORT\n")
            f.write(f"Section: {section_name}\n")
            f.write(f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 60 + "\n\n")
            
            total_missing = sum(era_data['missing_files'] for era_data in missing_report.values())
            f.write(f"Total Missing Files: {total_missing}\n")
            f.write(f"Eras Affected: {len(missing_report)}\n\n")
            
            for era, era_data in missing_report.items():
                f.write("=" * 60 + "\n")
                f.write(f"ERA: {era}\n")
                f.write(f"Missing: {era_data['missing_files']}/{era_data.get('total_files', 0)} files\n")
                f.write("=" * 60 + "\n\n")
                
                for song_name, link in era_data.get('missing_details', []):
                    f.write(f"  - {song_name}\n")
                    f.write(f"    {link}\n\n")
        
        print(f"\n📝 Missing songs log saved to: {log_filename}")
        return log_filename
    except Exception as e:
        print(f"\n⚠️  Could not save log: {e}")
        return None


def scan_existing_downloads(section_name):
    """Scan for already downloaded eras"""
    print("\n🔍 Scanning for existing downloads...")
    
    existing_eras = []
    all_folders = [f for f in os.listdir('.') if os.path.isdir(f)]
    
    for era in ERAS:
        folder_name = f"{era}_{section_name}".replace(':', '-').replace('/', '-')
        if folder_name in all_folders:
            try:
                files = [f for f in os.listdir(folder_name) if os.path.isfile(os.path.join(folder_name, f))]
                if files:
                    existing_eras.append(era)
                    print(f"  ✓ Found: {era} ({len(files)} files)")
            except:
                pass
    
    if existing_eras:
        print(f"\n📦 Found {len(existing_eras)} era(s) already downloaded")
    else:
        print(f"  No existing downloads found")
    
    return existing_eras


def main():
    print("=" * 60)
    print("YeTracker Archiver")
    print("=" * 60)
    
    # Check if user wants to retry from a failed log
    if len(sys.argv) > 1:
        if sys.argv[1] == '--retry' and len(sys.argv) > 2:
            log_file = sys.argv[2]
            if os.path.exists(log_file):
                use_parallel = input("\n⚡ Use parallel downloads? (y/n): ").strip().lower()
                retry_from_failed_log(log_file, parallel_mode=(use_parallel == 'y'))
                return
            else:
                print(f"❌ Failed log file not found: {log_file}")
                return
        elif sys.argv[1] == '--help':
            print("\nUsage:")
            print("  python3 main.py                    # Normal mode")
            print("  python3 main.py --retry FAILED_unreleased_123.txt   # Retry failed downloads")
            return
    
    SHEET_ID = "1eaicIfJB2gSGvHE_9jQ8oLlYnYe8-kNv41nSZKMso-s"
    
    fetch_google_sheet_tabs(SHEET_ID)
    
    if not os.path.exists('tracker-tabs'):
        print("\n❌ Error: 'tracker-tabs' folder not found!")
        return
    
    tsv_files = [f for f in os.listdir('tracker-tabs') if f.endswith('.tsv')]
    if not tsv_files:
        print("\n❌ Error: No .tsv files found in 'tracker-tabs' folder!")
        return
    
    print("\n📋 Available Eras:")
    for i, era in enumerate(ERAS, 1):
        print(f"  {i:2d}. {era}")
    
    print(f"\n  {'0':>2}. 🔥 DOWNLOAD ALL ERAS (nonstop mode)")
    
    selected_eras = []
    download_all = False
    
    while True:
        try:
            choice = input("\n🎵 Enter era number (or 0 for all): ").strip()
            era_choice = int(choice)
            
            if era_choice == 0:
                download_all = True
                selected_eras = list(ERAS)
                print(f"✅ Selected ALL {len(ERAS)} eras!")
                break
            elif 1 <= era_choice <= len(ERAS):
                selected_eras = [ERAS[era_choice - 1]]
                break
            else:
                print("Invalid number. Try again.")
        except ValueError:
            print("Please enter a number.")
    
    print(f"\n📋 Available TSV files:")
    for i, f in enumerate(tsv_files, 1):
        print(f"  {i}. {f}")
    
    while True:
        try:
            choice = input("\n📄 Enter file number: ").strip()
            file_index = int(choice) - 1
            if 0 <= file_index < len(tsv_files):
                selected_file = tsv_files[file_index]
                break
            else:
                print("Invalid number. Try again.")
        except ValueError:
            print("Please enter a number.")
    
    tsv_path = os.path.join('tracker-tabs', selected_file)
    section_name = os.path.splitext(selected_file)[0]
    
    # Continue with normal download all or single era mode
    if download_all:
        existing_eras = scan_existing_downloads(section_name)
        eras_to_download = [era for era in selected_eras if era not in existing_eras]
        
        if not eras_to_download:
            print("\n✅ All eras already downloaded!")
            print("Run individual eras to download missing files.")
            return
        
        print(f"\n📋 Eras to download: {len(eras_to_download)}/{len(ERAS)}")
        print(f"⏭️  Skipping {len(existing_eras)} already downloaded era(s)")
        
        selected_eras = eras_to_download
    
    print(f"\n📁 Output folder base: {section_name}")
    
    if len(selected_eras) == 1:
        print(f"\n📦 Ready to download: {selected_eras[0]} from {selected_file}")
        parallel_mode = False
    else:
        print(f"\n📦 Ready to download {len(selected_eras)} eras from {selected_file}")
        print(f"⚠️  This will run nonstop until complete!")
        
        create_pause_instructions()
        
        use_parallel = input("\n⚡ Use parallel downloads (3x faster)? (y/n): ").strip().lower()
        parallel_mode = (use_parallel == 'y')
        
        if parallel_mode:
            print("✅ Parallel mode enabled - downloading 3 files at once!")
        else:
            print("📝 Sequential mode - downloading one file at a time")
    
    proceed = input("\n🚀 Start downloading? (y/n): ").strip().lower()
    if proceed != 'y':
        print("Cancelled.")
        return
    
    print(f"\n{'=' * 60}")
    print("Starting downloads...")
    print('=' * 60)
    
    start_time = time.time()
    
    overall_stats = {'total_songs': 0, 'total_downloads': 0, 'successful': 0, 'failed': 0, 'eras_completed': 0}
    failed_downloads = []
    
    for era_num, selected_era in enumerate(selected_eras, 1):
        if check_for_pause():
            print(f"\n{'⏸️ ' * 30}")
            print("⏸️  PAUSED - Delete PAUSE.txt to resume")
            print(f"{'⏸️ ' * 30}")
            while check_for_pause():
                time.sleep(2)
            print(f"\n{'▶️ ' * 30}")
            print("▶️  RESUMING...")
            print(f"{'▶️ ' * 30}\n")
        
        if len(selected_eras) > 1:
            print(f"\n{'🔹' * 30}")
            print(f"📀 ERA {era_num}/{len(selected_eras)}: {selected_era}")
            
            progress_pct = (era_num - 1) / len(selected_eras) * 100
            elapsed = time.time() - start_time
            if era_num > 1:
                est_total = elapsed / (era_num - 1) * len(selected_eras)
                est_remaining = est_total - elapsed
                remaining_hours = int(est_remaining // 3600)
                remaining_mins = int((est_remaining % 3600) // 60)
                print(f"⏱️  Progress: {progress_pct:.1f}% | Elapsed: {int(elapsed//60)}m | ETA: ~{remaining_hours}h {remaining_mins}m")
            print(f"{'🔹' * 30}")
        
        if len(selected_eras) > 1:
            output_folder = f"ALL_ERAS_{section_name}".replace(':', '-').replace('/', '-')
        else:
            output_folder = f"{selected_eras[0]}_{section_name}".replace(':', '-').replace('/', '-')
        os.makedirs(output_folder, exist_ok=True)
        
        songs = parse_tsv_file(tsv_path, selected_era, silent=(len(selected_eras) > 1))
        
        if not songs:
            print(f"⚠️  No songs found for {selected_era}")
            continue
        
        print(f"✅ Found {len(songs)} song(s) for {selected_era}")
        overall_stats['total_songs'] += len(songs)
        
        if parallel_mode and len(selected_eras) > 1:
            download_songs_parallel(songs, output_folder, overall_stats, failed_downloads, selected_era, max_workers=3)
        else:
            for song in songs:
                if check_for_pause():
                    print(f"\n{'⏸️ ' * 30}")
                    print("⏸️  PAUSED - Delete PAUSE.txt to resume")
                    print(f"{'⏸️ ' * 30}")
                    while check_for_pause():
                        time.sleep(2)
                    print(f"\n{'▶️ ' * 30}")
                    print("▶️  RESUMING...")
                    print(f"{'▶️ ' * 30}\n")
                
                print(f"\n🎵 {song['name']}")
                for link in song['links']:
                    overall_stats['total_downloads'] += 1
                    result = download_file(link, output_folder)
                    if result:
                        overall_stats['successful'] += 1
                        print(f"  ✅ Downloaded (or already exists)")
                    else:
                        overall_stats['failed'] += 1
                        print(f"  ❌ Failed")
                        failed_downloads.append({
                            'song_name': song['name'],
                            'link': link,
                            'output_folder': output_folder,
                            'era': selected_era
                        })
        
        overall_stats['eras_completed'] += 1
    
    # Auto-retry failed downloads
    retry_round = 1
    max_retry_rounds = 5
    
    while failed_downloads and len(selected_eras) > 1 and retry_round <= max_retry_rounds:
        print(f"\n{'🔄' * 30}")
        if retry_round == 1:
            print(f"🔄 AUTO-RETRY PHASE - {len(failed_downloads)} failed download(s)")
        else:
            print(f"🔄 AUTO-RETRY ROUND #{retry_round} - {len(failed_downloads)} still failed")
        print(f"🔄 Automatically retrying in 5 seconds... (Ctrl+C to skip)")
        print(f"{'🔄' * 30}")
        
        try:
            time.sleep(5)
        except KeyboardInterrupt:
            print("\n⏭️  Skipping retry phase...")
            break
        
        print(f"\n{'=' * 60}")
        print(f"Retrying failed downloads (Attempt #{retry_round})...")
        print('=' * 60)
        
        still_failed = []
        
        for failed in failed_downloads:
            if check_for_pause():
                print(f"\n{'⏸️ ' * 30}")
                print("⏸️  PAUSED - Delete PAUSE.txt to resume")
                print(f"{'⏸️ ' * 30}")
                while check_for_pause():
                    time.sleep(2)
                print(f"\n{'▶️ ' * 30}")
                print("▶️  RESUMING...")
                print(f"{'▶️ ' * 30}\n")
            
            print(f"\n🔄 Retrying: {failed['song_name']} ({failed['era']})")
            
            result = download_file(failed['link'], failed['output_folder'])
            if result:
                overall_stats['successful'] += 1
                overall_stats['failed'] -= 1
                print(f"  ✅ Success!")
            else:
                still_failed.append(failed)
                print(f"  ❌ Still failed")
        
        print(f"\n🔄 Retry round #{retry_round}: {len(failed_downloads) - len(still_failed)} recovered, {len(still_failed)} still failing")
        
        failed_downloads = still_failed
        retry_round += 1
        
        if not failed_downloads:
            print("🎉 All files successfully downloaded!")
            break
    
    end_time = time.time()
    total_elapsed = end_time - start_time
    elapsed_hours = int(total_elapsed // 3600)
    elapsed_mins = int((total_elapsed % 3600) // 60)
    elapsed_secs = int(total_elapsed % 60)
    
    # Generate failed log if there are still failures
    if len(selected_eras) > 1 and overall_stats['failed'] > 0:
        print(f"\n{'📝' * 30}")
        print("Generating failed downloads log...")
        print(f"{'📝' * 30}")
        
        log_file = save_failed_log(failed_downloads, section_name)
        
        if log_file:
            print(f"\n💡 To retry all failed downloads, run:")
            print(f"   python3 main.py --retry {log_file}")
    
    print(f"\n{'=' * 60}")
    print(f"✅ ALL DOWNLOADS COMPLETE!")
    print(f"{'=' * 60}")
    print(f"📊 Statistics:")
    print(f"   Eras completed: {overall_stats['eras_completed']}/{len(selected_eras)}")
    print(f"   Total songs: {overall_stats['total_songs']}")
    print(f"   Total files: {overall_stats['total_downloads']}")
    print(f"   ✅ Successful: {overall_stats['successful']}")
    print(f"   ❌ Failed: {overall_stats['failed']}")
    print(f"   ⏱️  Total time: {elapsed_hours}h {elapsed_mins}m {elapsed_secs}s")
    print('=' * 60)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Cancelled by user.")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
