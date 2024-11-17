# Script to redact text from a PDF

import fitz as PyMuPdf
import argparse
import re
import os
from pathlib import Path

def load_args():
    """
    Args parsing function
    """
    args = argparse.ArgumentParser()
    args.add_argument('input_path', metavar='Input PDF file path', action='store', type=str, help='Path to input PDF')
    args.add_argument('output_path', metavar='Output PDF file path', action='store', type=str, help='Output path for final PDF file')
    args.add_argument('-redact', '-r', dest='redactions', metavar='Redaction string', action='extend', nargs="+", type=str, help='Regex match strings to redact', required=True)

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

    max_print_length = os.get_terminal_size()[0] -4 -2 # Console width - tab size - two " chars
    compiled_regexes = [re.compile(redaction) for redaction in args.redactions]

    print('Redacting...')

    # Iterate pages
    for page_n, page in enumerate(working_pdf):
        # Extract text blocks
        page_text_blocks = page.get_text('blocks')

        redactions: 'set[str]' = set()
        for compiled_re in compiled_regexes:
            # Enumerate strings in text blocks with regex match
            text_matches = [w for w in page_text_blocks if compiled_re.search(w[4])]

            # Flag matches for redaction
            for quad in text_matches:
                page.add_redact_annot(quad[:4], fill=False) # :4 slices the block into a coordinate

            page.apply_redactions(
                images=PyMuPdf.PDF_REDACT_IMAGE_NONE,
                graphics=PyMuPdf.PDF_REDACT_LINE_ART_NONE,
                text=PyMuPdf.PDF_REDACT_TEXT_REMOVE
            )

            redactions.update([match[4].replace("\r"," ").replace("\n"," ").strip()[:max_print_length] for match in text_matches])

        if len(redactions) > 0:
            print(f'Page {page_n+1}/{len(working_pdf)} redacted {len(text_matches)} text items:')
            for formatted_match in redactions:
                print(f'\t\"{formatted_match}\"')

    print('Writing output...')

    working_pdf.save(args.output_path, garbage=4, deflate=True, no_new_id=True)

    print('Complete')

if __name__ == "__main__":
    main()