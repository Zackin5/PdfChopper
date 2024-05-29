# Script to resize images in a PDF

import fitz as PyMuPdf
import argparse
import traceback
import io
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


def alias_output_ext(output_ext: str):
    match output_ext.lower():
        case 'jpx' | 'jpg':
            return 'jpeg'
        case _:
            return output_ext

def is_transparent(img):
    # Via https://stackoverflow.com/questions/43864101/python-pil-check-if-image-is-transparent
    if img.info.get("transparency", None) is not None:
        return True
    if img.mode == "P":
        transparent = img.info.get("transparency", -1)
        for _, index in img.getcolors():
            if index == transparent:
                return True
    elif img.mode == "RGBA":
        extrema = img.getextrema()
        if extrema[3][0] < 255:
            return True

    return False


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
        for image_n, image_ref in enumerate(page.get_images()):
            try:
                image = working_pdf.extract_image(image_ref[0])


                # Load image binary
                image_bytes = io.BytesIO(image['image'])
                pil_img = Image.open(image_bytes)

                pil_img.save(f"temp\{page_n}_{image_n}_0.{image['ext']}")

                # Skip images using a transparency mask
                if image['smask'] > 0:
                    continue

                # Calculate new image size
                image_ratio = image['height'] / image['width']
                image_bboxes = page.get_image_rects(image_ref)

                image_bbox_size = (image['xres'], image['yres'])
                for bbox in image_bboxes:
                    # Get largest bbox
                    bbox_size = (bbox.x1 - bbox.x0, bbox.y1 - bbox.y0)
                    if bbox_size[0] > image_bbox_size[0] or bbox_size[1] > image_bbox_size[1]:
                        image_bbox_size = bbox_size

                image_page_size_ratio = (image_bbox_size[0] / page_bbox.x1, image_bbox_size[1] / page_bbox.y1)
                output_height = int(args.output_resolution * image_page_size_ratio[1]) or 1
                output_width = int(output_height / image_ratio) or 1

                # print(f"From {image['width']}x{image['height']} to {output_width}x{output_height}")

                # Break if we're going to upscale an image
                if output_width >= image['width'] or output_height >= image['height']:
                    continue

                # Resize image
                resized_image = pil_img.resize((output_width, output_height))

                # Debug save
                # resized_image.save(f"temp\{page_n}_{image_n}_1.{image['ext']}")

                # Store image in a BytesIO and save it to the PDF
                output_stream = io.BytesIO()
                if is_transparent(pil_img):
                    resized_image.save(output_stream, alias_output_ext(image['ext']), optimize=True)
                else:
                    resized_image.save(output_stream, 'jpeg', optimize=True)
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