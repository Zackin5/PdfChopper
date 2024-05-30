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
    args.add_argument('-res', '-r', dest='output_resolution', metavar='Output image resolution', action='store', type=int, help='Target page output height for images', default=1920)
    args.add_argument('-debug', '-d', dest='debug', action='store_true', help='Writes debug output to ./temp')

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


def resize_image(pdf_image, xref, page: PyMuPdf.Page, output_res: tuple[int], transparent: bool = False, 
                 debug: bool = False, debug_name_prefix: str = ''):
    # Break if we're going to upscale an image
    if output_res[0] >= pdf_image['width'] or output_res[1] >= pdf_image['height']:
        return

    # Load image pixelmap info
    image_pixmap = PyMuPdf.Pixmap(pdf_image['image'])

    # Resize single pixel color images to 1x1
    if image_pixmap.is_unicolor:
        output_res = (1,1)

    # Load image binary
    image_bytes = io.BytesIO(pdf_image['image'])
    pil_img = Image.open(image_bytes)

    # TODO: why does resaving a masked image break transparency?
    if pdf_image['smask'] > 0:
        return
    
    if image_pixmap.is_monochrome:
        if debug:
            print("debug: is monochrome")

        pil_img.convert(mode='1')

    # Resize image
    resized_image = pil_img.resize(output_res)

    # Determine output format (eg, if we can strip transparency)
    output_ext = 'jpeg'
    if transparent or pdf_image['smask'] > 0 or is_transparent(pil_img):
        output_ext = alias_output_ext(pdf_image['ext'])

    if debug and output_ext is not pdf_image['ext']:
        print(f"debug: from {pdf_image['ext']} to {output_ext}")

    # Debug save
    if debug:
        pil_img.save(f"temp\{debug_name_prefix}_i.{pdf_image['ext']}")
        resized_image.save(f"temp\{debug_name_prefix}_o.{output_ext}")

    # Store image in a BytesIO and save it to the PDF
    output_stream = io.BytesIO()
    resized_image.save(output_stream, output_ext, optimize=True)
    page.replace_image(xref, stream=output_stream)


def sort_smask_images(image_list: list) -> tuple[list]:
    '''
    Splits list of images into normal and mask images.
    List 1 are normal images. 
    List 2 is a dictionary, with the key being the xref of a smask, and the value being a list of images using the mask
    '''

    # Find transparent images IDs
    smask_ids: dict[int, list[int]] = {}
    for image in image_list:
        xref = image[0]
        smask_ref = image[1]

        if smask_ref > 0:
            if smask_ref not in smask_ids:
                smask_ids[smask_ref] = [xref]
            else:
                smask_ids[smask_ref].append(xref)

    # Split list and rejoin with smask images at end
    normal_images: list = []

    # Get normal images
    for image in image_list:
        xref = image[0]
        if not xref in smask_ids:
            normal_images.append(image)

    return (normal_images, smask_ids)


def calculate_image_resize(image, image_xref: int, page: PyMuPdf.Page, output_resolution_y: int) -> tuple[int]:
    page_bbox = page.bound()

    image_ratio = image['height'] / image['width']
    image_bboxes = page.get_image_rects(image_xref)

    image_bbox_size = (image['xres'], image['yres'])
    for bbox in image_bboxes:
        # Get largest bbox
        bbox_size = (bbox.x1 - bbox.x0, bbox.y1 - bbox.y0)
        if bbox_size[0] > image_bbox_size[0] or bbox_size[1] > image_bbox_size[1]:
            image_bbox_size = bbox_size

    image_page_size_ratio = (image_bbox_size[0] / page_bbox.x1, image_bbox_size[1] / page_bbox.y1)
    output_height = int(output_resolution_y * image_page_size_ratio[1]) or 1
    output_width = int(output_height / image_ratio) or 1

    return (output_width, output_height)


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
        img_count = 0

        # Get images in page
        images, masks = sort_smask_images(page.get_images())

        # Process images
        for image_n, image_ref in enumerate(images):
            try:
                xref = image_ref[0]
                image = working_pdf.extract_image(xref)

                # Calculate new image size
                output_res = calculate_image_resize(image, xref, page, args.output_resolution)

                if args.debug:
                    print(f"debug: image {page_n}:{xref} from {image['width']}x{image['height']} to {output_res[0]}x{output_res[1]}")

                # Resize image
                resize_image(image, xref, page, (output_res[0], output_res[1]),
                             debug=args.debug, debug_name_prefix=f"{page_n}_{xref}")

            except Exception as e:
                print(f"EXCEPTION AT {page_n}:{image_n}")
                traceback.print_exception(e)

            img_count += 1

        # Process image masks
        for mask_n, smask_info in enumerate(masks.items()):
            try:
                mask_xref = smask_info[0]
                image_xrefs = smask_info[1]
                mask = working_pdf.extract_image(mask_xref)

                # Get size of largest image using mask
                output_res = (0,0)
                for image_xref in image_xrefs:
                    image = working_pdf.extract_image(image_xref)

                    if image['width'] * image['height'] > output_res[0] * output_res[1]:
                        output_res = (image['width'], image['height'])

                if args.debug:
                    print(f"debug: mask {page_n}:{xref} from {image['width']}x{image['height']} to {output_res[0]}x{output_res[1]}")

                # Resize mask with parent image dimensions
                resize_image(mask, mask_xref, page, (output_res[0], output_res[1]), transparent=True,
                             debug=args.debug, debug_name_prefix=f"{page_n}_{mask_xref}m")

            except Exception as e:
                print(f"EXCEPTION AT {page_n}:m{mask_n}")
                traceback.print_exception(e)
            
            img_count += 1

        # Info output
        if img_count > 0:
            print(f'Page {page_n+1}/{len(working_pdf)} had {img_count} images')

    print('Writing output...')

    working_pdf.save(args.output_path, garbage=4, deflate=True, no_new_id=True)

    print('Complete')

if __name__ == "__main__":
    main()