# Script to resize images in a PDF

from pikepdf import Pdf, PdfImage, Name
import argparse
import zlib
import traceback

def load_args():
    """
    Args parsing function
    """
    args = argparse.ArgumentParser()
    args.add_argument('inputPath', metavar='Input PDF file path', action='store', type=str, help='Path to input PDF')
    args.add_argument('outputPath', metavar='Output PDF file path', action='store', type=str, help='Output path for final PDF file')

    return args.parse_args()


####################
## Entry function ##
####################

def main():
    """
    Entry function
    """
    args = load_args()

    working_pdf = Pdf.open(args.inputPath)

    # Iterate pages
    for page_n, page in enumerate(working_pdf.pages):
        img_count = 0

        # Iterate images in pages
        for image in page.images.values():
            try:
                raw_img = PdfImage(image).as_pil_image()

                # Reside image
                output_width = int(raw_img.width / 2) or 1
                output_height = int(raw_img.height / 2) or 1
                resized_image = raw_img.resize((output_width, output_height))

                # Save image to PDF and update size information
                image.write(zlib.compress(resized_image.tobytes()), filter=Name("/FlateDecode"))
                image.Width = output_width
                image.Height = output_height
            except Exception as e:
                traceback.print_exception(e)

            img_count += 1

        # Info output
        if img_count > 0:
            print(f'Page {page_n+1} had {img_count} images')

    print('Writing output...')

    working_pdf.save(args.outputPath)

    print('Complete')

if __name__ == "__main__":
    main()