import os, pathlib
import gzip
import gc

from osgeo import gdal,osr
import utm

import rasterio
from rasterio.plot import show
from rasterio.mask import mask
from rasterio.features import dataset_features, geometry_mask
from rasterio.warp import reproject, Resampling


import geopandas as gpd
import numpy as np

import operator


def grd2tif(infile):
    """Converts a grid file (could be compressed in .gz format, to a tif file)
    infile: complete path with extension of input file.
    
    Output: file in same location with .tif extension"""
    
    inextension = pathlib.Path(infile).suffix
    inname = infile.replace(inextension,'')

    if inextension == '.gz':
        with gzip.open(infile, 'rb') as f_in:
            with open(inname, 'wb') as f_out:
                f_out.write(f_in.read())
                infile = inname
                inextension = pathlib.Path(inname).suffix
   
    if inextension == '.grd':
        outfile = infile.replace('.grd', '.tif')
        gdal.Translate(outfile, infile, format = 'GTiff')
        return outfile
    
    elif inextension == '.tif':
        # print('File was already in .tif format')
        outfile = infile
        return outfile
    
    else:
        return print('Error: decompressed input file is not .grd nor .tif')
    
    
def clipRast(inRast, clipper, output):
    """inRast it's a tif file; clipper can be the path to a Geotif file or a geodataframe
    
    Example:
    inRast = tif
    clipper = admin0[admin0['GID_0'] == 'URY']
    output = '../tif_clipped.tif'
    
    By default, JPEG 90% compression.
    """
      
    if isinstance(clipper, str): #if it's a string, that assumes a .tif file
        with rasterio.open(clipper) as clip_src:
            # Read the data and transform of the clip raster
            clip_data = clip_src.read(1)
            clip_data[clip_data<0] = np.nan
            clip_transform = clip_src.transform

            # Define the clip mask based on the values of the clip raster
            clip_mask = clip_data >= 0
    elif isinstance(clipper, gpd.GeoDataFrame):
        clip_mask = clipper.geometry
    else:
        raise TypeError('Clipper is not a recognized format (.tif or geopandas gdf)')
            
    with rasterio.open(inRast) as src:
            # Read the data and transform of the input raster
            input_data = src.read(1)
            input_transform = src.transform

            # Clip the input raster based on the clip mask
            clipped_data, clipped_transform = mask(src, clip_mask, crop=True)

            # Update the metadata of the clipped raster
            clipped_meta = src.meta.copy()
            clipped_meta.update({
                'height': clipped_data.shape[1],
                'width': clipped_data.shape[2],
                'transform': clipped_transform
            })

    # Write the clipped raster to a new file
    with rasterio.open(output, 'w', **clipped_meta, compress='LZW') as dst:
        dst.write(clipped_data)

                
def projectRaster(filepath, crs):
    """Assigns a crs to a raster and overwrites it"""
    # Define the correct projection
    reference = gdal.Open(filepath, 1)
    
    old_crs = reference.GetProjection()
    
    if old_crs:
        reference = None
        return old_crs # print("The raster has a projection: ", old_crs)
    else:     # Set the new projection
        new_crs = osr.SpatialReference()
        new_crs.ImportFromEPSG(crs)  # For example, WGS 84
        reference.SetProjection(new_crs.ExportToWkt())
        reference = None  
        return new_crs # print("The raster did not have a projection, assigned: ", new_crs)

    
def reprojectRaster(filepath, crs):
    """Reprojects a raster into a new file. It gives the path to the reprojected file as output"""
    # Define the correct projection
    reference = gdal.Open(filepath, 1)    
    new_crs = osr.SpatialReference()
    new_crs.ImportFromEPSG(crs)  # For example, WGS 84

    # To rename using directly the crs chosen
    # if new_crs.IsProjected:
    #     proj = new_crs.GetAttrValue('projcs')    
    # outfile = filepath.replace('.tif', proj+'.tif')
    
    outfile = filepath.replace('.tif', '_UTM.tif')

    
    # Set the new projection
    ds_reprojected = gdal.Warp(outfile, reference, dstSRS=new_crs)
    
    # Close the files
    reference = None  
    ds_reprojected = None
    
    return outfile
    
    
def pixelarea(filepath, delete=False):
    """Using an input raster (check if it is in projected coordinate system UTM, if not convert using centroid of raster) 
    and obtain the pixel size in square meters. If delete = True, delete reprojected file in UTM.
    
    IN = filepath to the raster file
    OUT = float with area in square meters"""
    
    ds = gdal.Open(filepath,1)
    # Get the UTM zone for the centroid of the raster
    gt = ds.GetGeoTransform()
    center_x = gt[0] + (ds.RasterXSize * gt[1]) / 2
    center_y = gt[3] + (ds.RasterYSize * gt[5]) / 2
    lat, lon, zone_number, zone_letter = utm.from_latlon(center_y, center_x)
    zone_number = (zone_number + 100) if zone_letter <= 'M' else zone_number
    
    outfile = reprojectRaster(filepath, 32600 + zone_number)
    ds_reprojected = gdal.Open(outfile,1)
    
    # Get the pixel size in square meters
    gt_reprojected = ds_reprojected.GetGeoTransform()
    pixel_area_meters = abs(gt_reprojected[1] * gt_reprojected[5])  # Pixel width * Pixel height

    # Close the datasets
    ds = None
    ds_reprojected = None
    
    if delete:
        os.remove(outfile)
            
    return pixel_area_meters
    
    
def regridRaster(inputfile, referencefile, outputfile, dtype=gdal.GDT_CInt16):
    """Given an input raster and a reference raster, regrid the first one according to pixels from reference"""
    inputRast = gdal.Open(inputfile)
    inputProj = inputRast.GetProjection()
    inputTrans = inputRast.GetGeoTransform()
    inputMeta = inputRast.GetMetadata()

    reference = gdal.Open(referencefile, gdal.GA_ReadOnly)
    referenceProj = reference.GetProjection()
    referenceTrans = reference.GetGeoTransform()
    bandreference = reference.GetRasterBand(1)
    x = reference.RasterXSize
    y = reference.RasterYSize
    
    pixel = reference.GetGeoTransform()
    pix_width, pix_heigth = pixel[1], pixel[5]*-1


    driver= gdal.GetDriverByName('GTiff')
    #output = driver.Create(outputfile,x,y,1,gdalconst.GDT_Byte, options = ['COMPRESS=DEFLATE', 'PREDICTOR=1'])
    output = driver.Create(outputfile,x,y,1, dtype, options = ['COMPRESS=DEFLATE', 'PREDICTOR=1'])
    #output = driver.Create(outputfile,x,y,1,gdalconst.GDT_Float32)
    output.SetGeoTransform(referenceTrans)
    output.SetProjection(referenceProj)
    
    for k, v in inputMeta.items():
        output.SetMetadataItem(k, v)
    
    gdal.ReprojectImage(inputRast,output,'', referenceProj, gdal.GDT_Float32, gdal.GRA_NearestNeighbour)
    
    # If using gdal command, the raster are not aligned according to Reference file.
    # command = f'gdalwarp -overwrite -tr {pix_width} {pix_heigth} -r near -of GTiff -dstnodata NoData "{inputTIF}" "{outTIF}"'
    # os.system(command)
    
#gdal.ReprojectImage(input,output,inputProj,referenceProj,gdalconst.GRA_Max)
#gdal.ReprojectImage(input,output,inputProj,referenceProj,gdalconst.GRA_Average)
#gdal.ReprojectImage(input,output,inputProj,referenceProj,gdalconst.GRA_Med)
    
    inputRast = None
    
    del output

def nullRaster(inputfile, nodata, op, tonodata):
    """Convert some value to no Data in a raster
    inputFile = path to a raster file
    tonodata = the number to convert to No Data"""
    
    ops = {
            ">": operator.gt,   # Greater than
            "<": operator.lt,   # Less than
            ">=": operator.ge,  # Greater than or equal to
            "<=": operator.le,  # Less than or equal to
            "==": operator.eq,  # Equal to
            "!=": operator.ne   # Not equal to
        }    
    
    ds = gdal.Open(inputfile, 1)
    
    if ds is None:
        raise Exception("Could not open the raster")
    # # get number of bands
    # bands = ds.RasterCount
    # for x in range(1, bands+1):
    band = ds.GetRasterBand(1)

    array = band.ReadAsArray()
    array = np.where(ops[op](array, tonodata), nodata, array)

    band.WriteArray(array)
    band.SetNoDataValue(nodata)            # set the NoData value
    band.FlushCache()

    ds=None
    

def upscaleRaster(inputfile, referencefile, outputfile, function = Resampling.sum):
    """Create a raster using the values of the inputfile of a large pixel size, the pixel size of the refFile, of smaller size,
    function = a Resampling function, default Resampling.sum (can be average, nearest, bilinear, cubic)"""

    # Open the first raster (with the larger pixel size)
    with rasterio.open(referencefile) as src1:
        profile1 = src1.profile
        profile1.update(dtype=rasterio.float32)

    #     # Open the second raster (with the smaller pixel size)
        with rasterio.open(inputfile) as src2:
            profile2 = src2.profile

            # Reproject the second raster to match the parameters of the first raster
            with rasterio.open(outputfile, 'w', **profile1) as dst:
                reproject(
                    source=rasterio.band(src2, 1),
                    destination=rasterio.band(dst, 1),
                    src_transform=src2.transform,
                    src_crs=src2.crs,
                    dst_transform=src1.transform,
                    dst_crs= src1.crs,
                    resampling=function) # Use Resampling.sum to sum the values of overlapping pixels
        
        
def rasterproduction(tifs,outEmp, reference, gdf, outEmpRegrid=None):
    """creates a tif distributing the values a of a geodataframe following a reference raster"""
    pixarea = pixelarea(tifs[0], delete = True) #pixel area in sq m
    
    for n in range(0,2):
        # Read Crop & Range tifs with area distribution to compute footprint
        din = gdal.Open(tifs[n])
        inputProj = din.GetProjection()
        inputTrans = din.GetGeoTransform()
        x = din.RasterXSize
        y = din.RasterYSize
        din = None

        # Read crop/graze tif for country
        with rasterio.open(tifs[n]) as dem: #Using metadata of crop/graze tifs
            affine = dem.transform
            meta = dem.meta
            raster1 = dem.read(1).astype(dtype=rasterio.float32)
            profile = dem.profile 
            # Write the result to a new raster
            profile.update(dtype=rasterio.float32)  # Update the data type if needed

            #Calculate densities to distribute values in pixels
            gdf['D_crop'] = gdf['emp_crop'] / gdf['A_crop_km2']
            gdf['D_crop'] = gdf['D_crop'].fillna(0) # Correct for NA
            gdf['D_graze'] = gdf['emp_graze'] / gdf['A_graze_km2']
            gdf['D_graze'] = gdf['D_graze'].fillna(0) # Correct for NA
            column = ['D_crop', 'D_graze']

            # Create an array to accumulate the burned values
            burned_accumulated = None

            # Assign values from the specific attribute column to the mask
            for val in gdf[column[n]]:
                # Create a mask from the vector geometries for the current value
                mask = geometry_mask(gdf[gdf[column[n]] == val].geometry, out_shape=(meta['height'], meta['width']), transform=meta['transform'], invert=True)
                if burned_accumulated is None:
                    burned_accumulated = mask * val
                else:
                    burned_accumulated += mask * val

            gc.collect()

            # Perform the multiplication
            raster1[raster1==255] = 0
            result = burned_accumulated * (raster1 / 200) * (pixarea/1e6) # the density of agricultural workers in each admin unit, multiply by the agricultural area in pixels.
            result[result<0]=0

            with rasterio.open(outEmp[n], 'w', **profile) as dst:
                dst.write(result, 1)

        gc.collect()

            # upscaleRaster(outEmp[n], reference[n], outEmpRegrid[n])