# Script to resize images in a PDF

import fitz as PyMuPdf
import argparse
import traceback
import io
from PIL import Image
from pathlib import Path

def load_args():
    """
    Args parsing function
    """
    args = argparse.ArgumentParser()
    args.add_argument('input_path', metavar='Input PDF file path', action='store', type=str, help='Path to input PDF')
    args.add_argument('output_path', metavar='Output PDF file path', action='store', type=str, help='Output path for final PDF file')
    args.add_argument('-redact', '-re', dest='redaction', metavar='Redaction string', action='store', type=str, help='Text string to redact', required=True)

    return args.parse_args()


####################
## Entry function ##
####################

def main():
    """
    Entry function
    """
    args = load_args()

    # Check output file isn't locked
    output_path = Path(args.output_path)
    if output_path.exists() and not output_path.is_dir():
        output_path.unlink(missing_ok=True)

    working_pdf = PyMuPdf.open(args.input_path)

    # Iterate pages
    for page_n, page in enumerate(working_pdf):
        # Convert text
        text_page = page.get_textpage()

        # Perform match
        text_matches = text_page.search(args.redaction, quads=True)

        for quad in text_matches:
            page.add_redact_annot(quad, fill=False)

        page.apply_redactions(
            images=0, #PDF_REDACT_IMAGE_NONE
            graphics=0, #PDF_REDACT_LINE_ART_NONE
            text=0 #PDF_REDACT_TEXT_REMOVE
        )

        print(f'Page {page_n+1}/{len(working_pdf)} redacted {len(text_matches)} text items')

    print('Writing output...')

    working_pdf.save(args.output_path, garbage=4, deflate=True, no_new_id=True)

    print('Complete')

if __name__ == "__main__":
    main()