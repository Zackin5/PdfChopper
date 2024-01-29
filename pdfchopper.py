# Script to resize images in a PDF

import fitz as PyMuPdf
import argparse
import zlib
import traceback
import io
from pikepdf import Pdf, PdfImage, Name
from PIL import Image

def load_args():
    """
    Args parsing function
    """
    args = argparse.ArgumentParser()
    args.add_argument('input_path', metavar='Input PDF file path', action='store', type=str, help='Path to input PDF')
    args.add_argument('output_path', metavar='Output PDF file path', action='store', type=str, help='Output path for final PDF file')
    args.add_argument('-res', '-r', dest='output_resolution', metavar='Output image resolution', action='store', type=int, help='Target page output height for images', default=1920)

    return args.parse_args()


####################
## Entry function ##
####################

def main():
    """
    Entry function
    """
    args = load_args()

    working_pdf = PyMuPdf.open(args.input_path)

    # Iterate pages
    for page_n, page in enumerate(working_pdf):
        page_bbox = page.bound()
        
        # Iterate images in pages
        img_count = 0
        for image_ref in page.get_images():
            try:
                # raw_img = PdfImage(image).as_pil_image()
                image = working_pdf.extract_image(image_ref[0])

                # Calculate new image size
                image_ratio = image['height'] / image['width']
                image_bbox = page.get_image_bbox(image_ref[7])
                image_bbox_size = (image_bbox.x1 - image_bbox.x0, image_bbox.y1 - image_bbox.y0)
                image_page_size_ratio = (image_bbox_size[0] / page_bbox.x1, image_bbox_size[1] / page_bbox.y1)
                output_height = int(args.output_resolution * image_page_size_ratio[1])
                output_width = int(output_height / image_ratio)

                # Break if we're going to upscale an image
                if output_width >= image['width'] or output_height >= image['height']:
                    continue

                print(f"{image_bbox_size}")
                print(f"{image_page_size_ratio}")

                print(f"i: {image['width']}x{image['height']}")
                print(f"o: {output_width}x{output_height}")

                # Load image binary
                image_bytes = io.BytesIO(image['image'])
                pil_img = Image.open(image_bytes)

                # Resize image
                resized_image = pil_img.resize((output_width, output_height))

                # Store image in a BytesIO and save it to the PDF
                output_stream = io.BytesIO()
                resized_image.save(output_stream, image['ext'])
                page.replace_image(image_ref[0], stream=output_stream)
            except Exception as e:
                traceback.print_exception(e)

            img_count += 1

        # Info output
        if img_count > 0:
            print(f'Page {page_n+1} had {img_count} images')

    print('Writing output...')

    working_pdf.save(args.output_path)

    print('Complete')

if __name__ == "__main__":
    main()