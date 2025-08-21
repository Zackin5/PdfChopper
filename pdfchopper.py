# Script to resize images in a PDF

import fitz as PyMuPdf
import argparse
import traceback
import io
from PIL import Image
from pathlib import Path
import numpy as np
import json
import asyncio
import copy

def load_args():
    """
    Args parsing function
    """
    args = argparse.ArgumentParser()
    args.add_argument('input_path', metavar='Input PDF file path', action='store', type=str, help='Path to input PDF')
    args.add_argument('output_path', metavar='Output PDF file path', action='store', type=str, help='Output path for final PDF file')
    args.add_argument('-res', '-r', dest='output_resolution', metavar='Output image resolution', action='store', type=int, help='Target page output height for images', default=1920)
    args.add_argument('-debug', '-d', dest='debug', action='store_true', help='Writes debug output to ./temp')
    args.add_argument('-ignorecmyk', '-icmyk', dest='ignore_cmyk', action='store_true', help='Ignores CMYK palette conversion')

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


def replace_masked_image(page: PyMuPdf.Page, xref: int, *, filename=None, pixmap=None, stream=None, mask_stream=None):
    # Copied straight from PyMuPdf source
    """Replace the image referred to by xref.

    Replace the image by changing the object definition stored under xref. This
    will leave the pages appearance instructions intact, so the new image is
    being displayed with the same bbox, rotation etc.
    By providing a small fully transparent image, an effect as if the image had
    been deleted can be achieved.
    A typical use may include replacing large images by a smaller version,
    e.g. with a lower resolution or graylevel instead of colored.

    Args:
        xref: the xref of the image to replace.
        filename, pixmap, stream: exactly one of these must be provided. The
            meaning being the same as in Page.insert_image.
    """
    doc = page.parent  # the owning document
    if not doc.xref_is_image(xref):
        raise ValueError("xref not an image")  # insert new image anywhere in page
    if bool(filename) + bool(stream) + bool(pixmap) != 1:
        raise ValueError("Exactly one of filename/stream/pixmap must be given")
    new_xref = page.insert_image(
        page.rect, filename=filename, stream=stream, pixmap=pixmap, mask=mask_stream
    )
    doc.xref_copy(new_xref, xref)  # copy over new to old
    last_contents_xref = page.get_contents()[-1]
    # new image insertion has created a new /Contents source,
    # which we will set to spaces now
    doc.update_stream(last_contents_xref, b" ")


def resize_image_bytes(image_bytes: io.BytesIO, output_res: tuple[int], image_ext: str) -> io.BytesIO:
    pil_img = Image.open(image_bytes)

    pil_img = pil_img.resize(output_res)

    output_stream = io.BytesIO()
    pil_img.save(output_stream, image_ext, optimize=True)

    return output_stream


async def resize_image(pdf_image, xref, page: PyMuPdf.Page, output_res: tuple[int], ignore_cmyk: bool = False, debug: bool = False, debug_name_prefix: str = ''):
    # Load image binary
    image_bytes = io.BytesIO(pdf_image['image'])
    pil_img = Image.open(image_bytes)

    # Debug save input
    if debug:
        try:
            output_dir = Path("temp")
            output_dir.mkdir(exist_ok=True)

            # Write input image (debug)
            pil_img.save(f"temp\{debug_name_prefix}_i_{pil_img.mode}.{pdf_image['ext']}")

            # Copy pdf info, truncate image data, write output (debug)
            with open(f"temp\{debug_name_prefix}.json", 'w') as f:
                imginfo = copy.copy(pdf_image)
                imginfo['image'] = None
                json.dump(imginfo, f, skipkeys=True, indent="")

        except Exception as e:
            # Debug exception hanlding
            traceback.print_exception(e)
            print(f"d{debug_name_prefix}: Failed to write debug image {debug_name_prefix}_i")

    # Break if we're going to upscale an image
    if output_res[0] >= pdf_image['width'] or output_res[1] >= pdf_image['height']:
        return

    # Resize image
    resized_image = pil_img.resize(output_res)

    # Handle special colourspace inversion cases
    if not ignore_cmyk and resized_image.mode in ('CMYK', 'L'):
        # https://stackoverflow.com/questions/33101659/convert-from-cmyk-to-rgb
        imgData = np.frombuffer(resized_image.tobytes(), dtype='B')
        invData = np.full(imgData.shape, 255, dtype='B')
        invData -= imgData
        resized_image = Image.frombytes(resized_image.mode, resized_image.size, invData.tobytes())
        if debug:
            # Write debug image
            try:
                resized_image.save(f"temp\{debug_name_prefix}_i_{resized_image.mode}_converted.{pdf_image['ext']}")
            except Exception as e:
                traceback.print_exception(e)
                print(f"d{debug_name_prefix}: Failed to write {resized_image.mode} converted debug image {debug_name_prefix}_i")

    # Determine output format (eg, if we can strip transparency)
    output_ext = 'jpeg'
    if is_transparent(pil_img):
        output_ext = alias_output_ext(pdf_image['ext'])

    if debug and output_ext is not pdf_image['ext']:
        print(f"d{debug_name_prefix}: from {pdf_image['ext']} ({resized_image.mode}) to {output_ext}")
    
    # Prep any transparency mask
    smask_bytes = None
    if pdf_image['smask'] > 0:
        smask_image = page.parent.extract_image(pdf_image['smask'])

        smask_bytes = resize_image_bytes(io.BytesIO(smask_image['image']), output_res, alias_output_ext(smask_image['ext']))

    # Debug save output
    if debug:
        try:
            resized_image.save(f"temp\{debug_name_prefix}_o.{output_ext}")
        except Exception as e:
            traceback.print_exception(e)
            print(f"d{debug_name_prefix}: Failed to write debug image {debug_name_prefix}_o")

    # Store image in a BytesIO and save it to the PDF
    output_stream = io.BytesIO()
    resized_image.save(output_stream, output_ext, optimize=True)

    if not smask_bytes:
        page.replace_image(xref, stream=output_stream)
    else:
        replace_masked_image(page, xref, stream=output_stream, mask_stream=smask_bytes)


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


async def calculate_image_resize(image, image_xref: int, page: PyMuPdf.Page, output_resolution_y: int) -> tuple[int]:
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


async def process_image(working_pdf, page_n, page, image_n, image_ref, output_resolution, ignore_cmyk: bool = False, debug: bool = False):
    try:
        xref = image_ref[0]
        image = working_pdf.extract_image(xref)
        debug_name_prefix=f"{page_n}_{xref}"
        if debug:
            print(f"d{debug_name_prefix}: start")

        # Calculate new image size
        output_res = await calculate_image_resize(image, xref, page, output_resolution)

        if debug:
            print(f"d{debug_name_prefix}: image {page_n}:{xref} from {image['width']}x{image['height']} to {output_res[0]}x{output_res[1]}")

        # Resize image
        await resize_image(image, xref, page, (output_res[0], output_res[1]),
                    ignore_cmyk,
                    debug, debug_name_prefix)

        if debug:
            print(f"d{debug_name_prefix}: end")

    except Exception as e:
        print(f"EXCEPTION AT {page_n}:{image_n}")
        traceback.print_exception(e)

####################
## Entry function ##
####################

async def main():
    """
    Entry function
    """
    args = load_args()

    # Check output file isn't locked
    output_path = Path(args.output_path)
    if output_path.exists() and not output_path.is_dir():
        output_path.unlink(missing_ok=True)

    working_pdf = PyMuPdf.open(args.input_path)

    print('Resizing images...')

    # Iterate pages
    for page_n, page in enumerate(working_pdf):

        # Get images in page
        images, masks = sort_smask_images(page.get_images())

        # Process images
        async with asyncio.TaskGroup() as processing_tasks:
            for image_n, image_ref in enumerate(images):
                processing_tasks.create_task(
                    process_image(working_pdf, page_n, page, image_n, image_ref, args.output_resolution, args.ignore_cmyk, args.debug))

        # Info output
        if len(images) > 0:
            print(f'Page {page_n+1}/{len(working_pdf)} had {len(images)} images')

    print('Writing output...')

    working_pdf.save(args.output_path, garbage=4, deflate=True, no_new_id=True)

    print('Complete')

if __name__ == "__main__":
    asyncio.run(main())