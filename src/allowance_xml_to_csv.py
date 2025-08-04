#!/usr/bin/env python3
"""allowance_xml_to_csv.py

CLI tool to convert one or more B0401 v3.1 e-allowance XML files into a single CSV.

Usage:
    python allowance_xml_to_csv.py -i INPUT_DIR -o OUTPUT_DIR [--uploader-phone PHONE]

The script follows the specification in 'docs/specs/spec-allowance-xml-to-csv.md'.
"""

import argparse
import csv
import logging
import msvcrt
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Dict, List, Optional

__version__ = "1.0.0"

# Namespace for B0401 v3.1 XML
NAMESPACE = {"inv": "urn:GEINV:eInvoiceMessage:B0401:3.1"}

# Column counts for each record type, based on the specification.
H_COLS = 6
M_COLS = 11
D_COLS = 9


def _get_text(elem, xpath: str) -> str:
    """Helper to fetch text from XML with namespace."""
    found = elem.find(xpath, NAMESPACE)
    return found.text.strip() if found is not None and found.text else ""


def _format_date(date_str: str) -> str:
    """Converts YYYYMMDD to YYYY/MM/DD."""
    if not date_str or len(date_str) != 8:
        return ""
    return f"{date_str[:4]}/{date_str[4:6]}/{date_str[6:]}"


def parse_allowance(xml_path: str) -> Optional[Dict[str, Any]]:
    """Parse a single allowance XML and return structured data."""
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except ET.ParseError:
        print(f"Warning: Could not parse XML file {xml_path}. Skipping.")
        return None

    main = root.find("inv:Main", NAMESPACE)
    if main is None:
        print(f"Warning: <Main> tag not found in {xml_path}. Skipping.")
        return None

    amount = root.find("inv:Amount", NAMESPACE)
    if amount is None:
        print(f"Warning: <Amount> tag not found in {xml_path}. Skipping.")
        return None

    details = root.find("inv:Details", NAMESPACE)
    if details is None:
        print(f"Warning: <Details> tag not found in {xml_path}. Skipping.")
        return None

    seller = main.find("inv:Seller", NAMESPACE)
    if seller is None:
        print(f"Warning: <Seller> tag not found in {xml_path}. Skipping.")
        return None

    buyer = main.find("inv:Buyer", NAMESPACE)
    if buyer is None:
        print(f"Warning: <Buyer> tag not found in {xml_path}. Skipping.")
        return None

    allowance_date_str = _get_text(main, "inv:AllowanceDate")
    allowance_date_obj = datetime.strptime(allowance_date_str, "%Y%m%d")

    return {
        "seller": {
            "Identifier": _get_text(seller, "inv:Identifier"),
            "Name": _get_text(seller, "inv:Name"),
            "Address": _get_text(seller, "inv:Address"),
        },
        "allowance": {
            "AllowanceNumber": _get_text(main, "inv:AllowanceNumber"),
            "AllowanceDate": _format_date(allowance_date_str),
            "AllowanceDateObject": allowance_date_obj,
            "BuyerID": _get_text(buyer, "inv:Identifier"),
            "BuyerName": _get_text(buyer, "inv:Name"),
            "BuyerAddress": _get_text(buyer, "inv:Address"),
            "SellerID": _get_text(seller, "inv:Identifier"),
            "SellerName": _get_text(seller, "inv:Name"),
            "SellerAddress": _get_text(seller, "inv:Address"),
            "TaxAmount": _get_text(amount, "inv:TaxAmount"),
            "TotalAmount": _get_text(amount, "inv:TotalAmount"),
        },
        "items": [
            {
                "OriginalDescription": _get_text(item, "inv:OriginalDescription"),
                "OriginalInvoiceNumber": _get_text(item, "inv:OriginalInvoiceNumber"),
                "OriginalInvoiceDate": _format_date(
                    _get_text(item, "inv:OriginalInvoiceDate")
                ),
                "Quantity": _get_text(item, "inv:Quantity"),
                "UnitPrice": _get_text(item, "inv:UnitPrice"),
                "Amount": _get_text(item, "inv:Amount"),
                "Tax": _get_text(item, "inv:Tax"),
                "TaxType": _get_text(item, "inv:TaxType"),
            }
            for item in details.findall("inv:ProductItem", NAMESPACE)
        ],
    }


def build_h_record(seller: dict, phone: str = "") -> List[str]:
    """Builds the H (Header) record."""
    row = [""] * H_COLS
    row[0] = "H"
    row[1] = seller["Identifier"]
    row[2] = seller["Name"]
    row[3] = seller["Address"]
    row[4] = phone if phone else "03-3631230"
    row[5] = "CRE_ALW"
    return row


def build_m_record(alw: dict) -> List[str]:
    """Builds the M (Master) record for an allowance."""
    row = [""] * M_COLS
    row[0] = "M"
    row[1] = alw["AllowanceNumber"]
    row[2] = alw["AllowanceDate"]
    row[3] = alw["BuyerID"]
    row[4] = alw["BuyerName"]
    row[5] = alw["BuyerAddress"]
    row[6] = alw["SellerID"]
    row[7] = alw["SellerName"]
    row[8] = alw["SellerAddress"]
    row[9] = alw["TaxAmount"]
    row[10] = alw["TotalAmount"]
    return row


def build_d_record(item: dict) -> List[str]:
    """Builds the D (Detail) record for an allowance item."""
    row = [""] * D_COLS
    row[0] = "D"
    row[1] = item["OriginalDescription"]
    row[2] = item["OriginalInvoiceNumber"]
    row[3] = item["OriginalInvoiceDate"]
    row[4] = item["Quantity"]
    # row[5] = item["UnitPrice"]
    row[5] = str(round(float(item["Amount"]) / float(item["Quantity"]), 2))
    row[6] = item["Amount"]
    row[7] = item["Tax"]
    row[8] = item["TaxType"]
    return row


def write_csv(rows: List[List[str]], out_path: str, encoding: str = "utf-8-sig"):
    """Writes the provided rows to a CSV file."""
    with open(out_path, "w", newline="", encoding=encoding) as f:
        writer = csv.writer(f)
        writer.writerows(rows)


def get_base_path():
    """Gets the base path, accounting for PyInstaller."""
    if getattr(sys, "frozen", False):
        # Running as a bundle
        base_path = os.path.dirname(sys.executable)
    else:
        # Running as a script
        base_path = os.path.dirname(os.path.abspath(__file__))
    return base_path


def setup_logging(log_dir: str, mode: str) -> logging.Logger:
    """Setup logging for auto mode."""
    if mode != "auto":
        return None

    os.makedirs(log_dir, exist_ok=True)
    now = datetime.now()
    log_filename = f"allowance_xml_to_csv_{now.strftime('%Y%m%d_%H%M%S')}.log"
    log_path = os.path.join(log_dir, log_filename)

    logger = logging.getLogger("allowance_xml_to_csv")
    logger.setLevel(logging.INFO)

    # Clear any existing handlers
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)

    # File handler
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.INFO)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)

    # Formatter
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


def create_timestamped_dir(base_dir: str) -> str:
    """Create timestamped directory structure: base_dir/YYYYMMDD/HH/"""
    now = datetime.now()
    date_str = now.strftime("%Y%m%d")
    hour_str = now.strftime("%H")

    timestamped_dir = os.path.join(base_dir, date_str, hour_str)
    os.makedirs(timestamped_dir, exist_ok=True)
    return timestamped_dir


def move_file_to_dir(
    src_path: str, dest_dir: str, logger: logging.Logger = None
) -> bool:
    """Move a file to destination directory. Returns True if successful."""
    try:
        filename = os.path.basename(src_path)
        dest_path = os.path.join(dest_dir, filename)
        shutil.move(src_path, dest_path)
        if logger:
            logger.info(f"Moved {src_path} to {dest_path}")
        return True
    except Exception as e:
        if logger:
            logger.error(f"Failed to move {src_path} to {dest_dir}: {e}")
        else:
            print(f"Error moving file {src_path}: {e}")
        return False


def main():
    """Main function to execute the script."""
    print(f"allowance_xml_to_csv.py v{__version__}")
    base_path = get_base_path()
    # print(f"Base path determined to be: {base_path}")

    parser = argparse.ArgumentParser(
        description="Convert B0401 XML files to a merged CSV.",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "manual"],
        default="auto",
        help="Operation mode: auto (for scheduled execution) or manual (default: manual)",
    )
    parser.add_argument("-i", "--input-dir", help="Folder with B0401 XML files.")
    parser.add_argument(
        "-o", "--output-dir", help="Folder to write the output CSV file."
    )
    parser.add_argument(
        "--backup-dir", help="Folder to backup processed XML files (auto mode only)"
    )
    parser.add_argument(
        "--error-dir", help="Folder to move failed XML files (auto mode only)"
    )
    parser.add_argument(
        "--uploader-phone",
        default="03-3631230",
        help="Seller phone number for the H record.",
    )
    parser.add_argument(
        "--skip-invalid",
        action="store_true",
        help="Skip invalid or unparseable XML files.",
    )
    args = parser.parse_args()

    # Set default paths based on mode
    if args.mode == "auto":
        if not args.input_dir:
            args.input_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\B0401\SRC"
            # args.input_dir = r"D:\Users\leamo\myCode\gng\src\test_auto\B0401\SRC"
        if not args.output_dir:
            args.output_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\B0401\OUTPUT"
            # args.output_dir = r"D:\Users\leamo\myCode\gng\src\test_auto\B0401\OUTPUT"
        if not args.backup_dir:
            args.backup_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\B0401\BAK"
            # args.backup_dir = r"D:\Users\leamo\myCode\gng\src\test_auto\B0401\BAK"
        if not args.error_dir:
            args.error_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\B0401\ERR"
            # args.error_dir = r"D:\Users\leamo\myCode\gng\src\test_auto\B0401\ERR"
    else:  # manual mode
        if not args.input_dir:
            args.input_dir = os.path.join(base_path, "input", "allowance")
        if not args.output_dir:
            args.output_dir = os.path.join(base_path, "output", "allowance")

    # Create directories if they don't exist
    os.makedirs(args.input_dir, exist_ok=True)
    os.makedirs(args.output_dir, exist_ok=True)

    # Setup logging and timestamped directories for auto mode
    logger = None
    if args.mode == "auto":
        os.makedirs(args.backup_dir, exist_ok=True)
        os.makedirs(args.error_dir, exist_ok=True)
        logger = setup_logging(args.output_dir, args.mode)
        if logger:
            logger.info(f"Starting allowance_xml_to_csv.py v{__version__} in auto mode")
            logger.info(f"Input directory: {args.input_dir}")
            logger.info(f"Output directory: {args.output_dir}")
            logger.info(f"Backup directory: {args.backup_dir}")
            logger.info(f"Error directory: {args.error_dir}")

    xml_paths = [
        os.path.join(args.input_dir, f)
        for f in os.listdir(args.input_dir)
        if f.lower().endswith(".xml")
    ]

    message = f"Found {len(xml_paths)} XML files in {args.input_dir}"
    print(message)
    if logger:
        logger.info(message)

    if not xml_paths:
        message = "No XML files found in the input directory."
        print(message)
        if logger:
            logger.info(message)
        if args.mode == "manual":
            print("Press any key to exit...")
            msvcrt.getch()
        sys.exit()

    allowances = []
    ref_seller_id = None
    ref_seller_info = None
    failed_files = []

    # Create timestamped directories for auto mode
    if args.mode == "auto":
        timestamped_backup_dir = create_timestamped_dir(args.backup_dir)
        timestamped_error_dir = create_timestamped_dir(args.error_dir)
        timestamped_output_dir = create_timestamped_dir(args.output_dir)

    for path in xml_paths:
        try:
            data = parse_allowance(path)
            if data is None:
                if args.mode == "auto":
                    # Move failed file to error directory
                    move_file_to_dir(path, timestamped_error_dir, logger)
                    failed_files.append(path)
                    continue
                elif args.skip_invalid:
                    continue
                else:
                    print(
                        f"Error processing file {path}. Use --skip-invalid to ignore."
                    )
                    print("Press any key to exit...")
                    msvcrt.getch()
                    sys.exit(1)

            current_seller_id = data["seller"]["Identifier"]
            if ref_seller_id is None:
                ref_seller_id = current_seller_id
                ref_seller_info = data["seller"]
            elif current_seller_id != ref_seller_id:
                error_msg = (
                    f"Error: Seller identifier mismatch. "
                    f"Expected {ref_seller_id}, but found {current_seller_id} in {os.path.basename(path)}."
                )
                print(error_msg)
                if logger:
                    logger.error(error_msg)
                if args.mode == "auto":
                    # Move failed file to error directory
                    move_file_to_dir(path, timestamped_error_dir, logger)
                    failed_files.append(path)
                    continue
                else:
                    print("Press any key to exit...")
                    msvcrt.getch()
                    sys.exit(2)

            allowances.append(data)

        except Exception as e:
            error_msg = f"Error processing file {path}: {e}"
            print(error_msg)
            if logger:
                logger.error(error_msg)
            if args.mode == "auto":
                # Move failed file to error directory
                move_file_to_dir(path, timestamped_error_dir, logger)
                failed_files.append(path)
                continue
            else:
                print("Press any key to exit...")
                msvcrt.getch()
                sys.exit(1)

    if not allowances:
        message = "No valid allowance data could be parsed from the XML files."
        print(message)
        if logger:
            logger.warning(message)
        if args.mode == "manual":
            print("Press any key to exit...")
            msvcrt.getch()
        sys.exit(3)

    # sort allowances by date/time, then by allowance number
    allowances.sort(
        key=lambda x: (
            x["allowance"]["AllowanceDateObject"],
            int(x["allowance"]["AllowanceNumber"][2:]),
        )
    )

    csv_rows = []
    csv_rows.append(build_h_record(ref_seller_info, args.uploader_phone))

    for alw_data in allowances:
        csv_rows.append(build_m_record(alw_data["allowance"]))
        for item in alw_data["items"]:
            csv_rows.append(build_d_record(item))

    first_no = allowances[0]["allowance"]["AllowanceNumber"]
    last_no = allowances[-1]["allowance"]["AllowanceNumber"]
    out_file = f"B0401_合併_{first_no}～{last_no}.csv"

    # Determine output path based on mode
    if args.mode == "auto":
        out_path = os.path.join(timestamped_output_dir, out_file)
    else:
        out_path = os.path.join(args.output_dir, out_file)

    write_csv(csv_rows, out_path)
    message = f"CSV file successfully generated: {out_path}"
    print(message)
    if logger:
        logger.info(message)

    # Move processed files to backup directory in auto mode
    if args.mode == "auto":
        successful_files = [path for path in xml_paths if path not in failed_files]
        for xml_path in successful_files:
            move_file_to_dir(xml_path, timestamped_backup_dir, logger)

        summary_msg = f"Processing completed. Processed: {len(successful_files)}, Failed: {len(failed_files)}"
        print(summary_msg)
        if logger:
            logger.info(summary_msg)
        print("Press any key to exit...")
        msvcrt.getch()
    else:
        print("Press any key to exit...")
        msvcrt.getch()


if __name__ == "__main__":
    main()
