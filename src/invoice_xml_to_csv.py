#!/usr/bin/env python3
"""xml_to_csv.py

CLI tool to convert one or more A0401 v3.1 e‑invoice XML files into a single CSV.

Usage:
    python xml_to_csv.py -i INPUT_DIR -o OUTPUT_DIR [--seller-phone PHONE]

The script follows the specification in PRD 'XML 轉 CSV 轉換器'.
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

NAMESPACE = {"inv": "urn:GEINV:eInvoiceMessage:A0401:3.1"}
# Column counts for each record type, based on CSV sample analysis.
H_COLS = 5
M_COLS = 22
D_COLS = 8


def _get_text(elem, xpath: str) -> str:
    """Helper to fetch text from XML with namespace."""
    found = elem.find(xpath, NAMESPACE)
    return found.text.strip() if found is not None and found.text else ""


def parse_invoice(xml_path: str) -> Optional[Dict[str, Any]]:
    """Parse a single invoice XML and return structured data."""
    tree = ET.parse(xml_path)
    root = tree.getroot()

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

    invoice_number = _get_text(main, "inv:InvoiceNumber")
    invoice_date = _get_text(main, "inv:InvoiceDate")  # YYYYMMDD
    invoice_time = _get_text(main, "inv:InvoiceTime")

    # Format date/time to YYYY/MM/DD HH:MM:SS
    dt = datetime.strptime(invoice_date + invoice_time, "%Y%m%d%H:%M:%S")
    formatted_dt = dt.strftime("%Y/%m/%d %H:%M:%S")

    # Tax rate as integer percent
    raw_tax_rate = _get_text(amount, "inv:TaxRate")
    tax_rate = int(round(float(raw_tax_rate) * 100)) if raw_tax_rate else ""

    return {
        "seller": {
            "Identifier": _get_text(seller, "inv:Identifier"),
            "Name": _get_text(seller, "inv:Name"),
            "Address": _get_text(seller, "inv:Address"),
        },
        "invoice": {
            "InvoiceNumber": invoice_number,
            "DateTime": formatted_dt,
            "DateTimeObject": dt,
            "InvoiceType": _get_text(main, "inv:InvoiceType"),
            "BuyerID": _get_text(buyer, "inv:Identifier"),
            "BuyerName": _get_text(buyer, "inv:Name"),
            "BuyerAddress": _get_text(buyer, "inv:Address"),
            "TaxType": _get_text(amount, "inv:TaxType"),
            "TaxRate": str(tax_rate),
            "SalesAmount": _get_text(amount, "inv:SalesAmount"),
            "TaxAmount": _get_text(amount, "inv:TaxAmount"),
            "TotalAmount": _get_text(amount, "inv:TotalAmount"),
        },
        "items": [
            {
                "Description": _get_text(item, "inv:Description"),
                "Quantity": _get_text(item, "inv:Quantity"),
                "UnitPrice": _get_text(item, "inv:UnitPrice"),
                "Amount": _get_text(item, "inv:Amount"),
            }
            for item in details.findall("inv:ProductItem", NAMESPACE)
        ],
    }


def build_h_record(seller: dict, phone: str = "") -> List[str]:
    row = [""] * H_COLS
    row[0] = "H"
    row[1] = seller["Identifier"]
    row[2] = seller["Name"]
    row[3] = seller["Address"]
    row[4] = phone if phone else "03-3631230"
    return row


def build_m_record(inv: dict) -> List[str]:
    row = [""] * M_COLS
    row[0] = "M"
    row[1] = inv["InvoiceNumber"]
    row[2] = inv["DateTime"]
    row[3] = inv["InvoiceType"]
    row[4] = inv["BuyerID"]
    row[5] = inv["BuyerName"]
    row[6] = inv["BuyerAddress"]
    row[7] = inv["TaxType"]
    row[8] = inv["TaxRate"]
    row[9] = inv["SalesAmount"]
    row[10] = inv["TaxAmount"]
    row[11] = inv["TotalAmount"]

    # For zero-rated invoices (TaxType=2, TaxRate=0), add extra fields
    # for customs clearance, based on a specific user requirement.
    if inv["TaxType"] == "2" and inv["TaxRate"] == "0":
        row[12] = "1"
        row[13] = "1"  # Column 14
        # Column 15 is intentionally blank.
        row[15] = "74"  # Column 16

    return row


def build_d_record(item: dict) -> List[str]:
    row = [""] * D_COLS
    row[0] = "D"
    row[1] = item["Description"]
    row[2] = item["Quantity"]
    row[3] = item["UnitPrice"]
    row[4] = item["Amount"]
    return row


def write_csv(rows: List[List[str]], out_path: str):
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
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
    log_filename = f"invoice_xml_to_csv_{now.strftime('%Y%m%d_%H%M%S')}.log"
    log_path = os.path.join(log_dir, log_filename)

    logger = logging.getLogger("invoice_xml_to_csv")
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
    print(f"invoice_xml_to_csv.py v{__version__}")
    base_path = get_base_path()
    # print(f"Base path determined to be: {base_path}")

    parser = argparse.ArgumentParser(
        description="Convert A0401 XML files to a merged CSV."
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "manual"],
        default="auto",
        help="Operation mode: auto (for scheduled execution) or manual (default: manual)",
    )
    parser.add_argument("-i", "--input-dir", help="Folder with A0401 XML files")
    parser.add_argument("-o", "--output-dir", help="Folder to write CSV")
    parser.add_argument(
        "--backup-dir", help="Folder to backup processed XML files (auto mode only)"
    )
    parser.add_argument(
        "--error-dir", help="Folder to move failed XML files (auto mode only)"
    )
    parser.add_argument(
        "--seller-phone", default="", help="Seller phone number (optional)"
    )
    args = parser.parse_args()

    # Set default paths based on mode
    if args.mode == "auto":
        if not args.input_dir:
            args.input_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\A0401\SRC"
        if not args.output_dir:
            args.output_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\A0401\OUTPUT"
        if not args.backup_dir:
            args.backup_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\A0401\BAK"
        if not args.error_dir:
            args.error_dir = r"C:\Users\Administrator\Desktop\EGUI\UpCast\A0401\ERR"
    else:  # manual mode
        if not args.input_dir:
            args.input_dir = os.path.join(base_path, "input", "invoice")
        if not args.output_dir:
            args.output_dir = os.path.join(base_path, "output", "invoice")

    print(f"Input directory: {args.input_dir}")
    print(f"Output directory: {args.output_dir}")
    # assert False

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
            logger.info(f"Starting invoice_xml_to_csv.py v{__version__} in auto mode")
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
        message = "No XML files found in input directory"
        print(message)
        if logger:
            logger.info(message)
        if args.mode == "manual":
            print("Press any key to exit...")
            msvcrt.getch()
        sys.exit()

    invoices = []
    ref_seller = None
    failed_files = []

    # Create timestamped directories for auto mode
    if args.mode == "auto":
        timestamped_backup_dir = create_timestamped_dir(args.backup_dir)
        timestamped_error_dir = create_timestamped_dir(args.error_dir)
        timestamped_output_dir = create_timestamped_dir(args.output_dir)

    for path in xml_paths:
        try:
            data = parse_invoice(path)
            if data is None:
                if args.mode == "auto":
                    # Move failed file to error directory
                    move_file_to_dir(path, timestamped_error_dir, logger)
                    failed_files.append(path)
                    continue
                else:
                    continue

            if ref_seller is None:
                ref_seller = data["seller"]
            elif data["seller"]["Identifier"] != ref_seller["Identifier"]:
                error_msg = f"Seller mismatch in file {path}"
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

            invoices.append(data)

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

    if not invoices:
        message = "No valid invoice data found in XML files."
        print(message)
        if logger:
            logger.warning(message)
        if args.mode == "manual":
            print("Press any key to exit...")
            msvcrt.getch()
        sys.exit(2)

    # sort invoices by date/time, then by invoice number
    invoices.sort(
        key=lambda x: (
            x["invoice"]["DateTimeObject"],
            int(x["invoice"]["InvoiceNumber"][2:]),
        )
    )

    rows = []

    rows.append(build_h_record(ref_seller, args.seller_phone))
    for inv in invoices:
        rows.append(build_m_record(inv["invoice"]))
        for item in inv["items"]:
            rows.append(build_d_record(item))

    first_no = invoices[0]["invoice"]["InvoiceNumber"]
    last_no = invoices[-1]["invoice"]["InvoiceNumber"]
    out_file = f"A0401_合併_{first_no}～{last_no}.csv"

    # Determine output path based on mode
    if args.mode == "auto":
        out_path = os.path.join(timestamped_output_dir, out_file)
    else:
        out_path = os.path.join(args.output_dir, out_file)

    write_csv(rows, out_path)
    message = f"CSV generated: {out_path}"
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
    else:
        print("Press any key to exit...")
        msvcrt.getch()


if __name__ == "__main__":
    main()
