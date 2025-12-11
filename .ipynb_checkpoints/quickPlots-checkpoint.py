import numpy as np
import geopandas as gpd
import os
import osmnx as ox

import rasterio
import matplotlib.pyplot as plt

def countryPlot(data, country, source = 'OSM', title = None, colorbar = 'values', cmap='jet'):
    """plot a raster with the contour of a country.
    data = raster in .tif or similar format
    borders = the country admin0
    source =  default OSM, extracts the information from OSM using OpenStreetMaps NetworkX package
    
    if not OSM, the path to a geopackage file with admin0 information
    
    cmap = default 'jet' """
    
    if source == 'OSM':
        area = ox.geocode_to_gdf({'country': country})
        borders = ox.project_gdf(area, to_crs=4326, to_latlong=False)  
    elif os.path.isfile(source):
        countryidx = list(gpd.read_file(source, layer = 0, ignore_geometry=True)['COUNTRY']).index(country)
        admin0 = gpd.read_file(source, layer = 0, rows = slice(countryidx,countryidx+1))
        borders = admin0.geometry
    else:
        raise TypeError('Source path is not valid')
        
    fig,ax=plt.subplots()
    
    if data is not None:
        with rasterio.open(data) as dem:
            affine = dem.transform
            array = dem.read(1, out_dtype='float32', masked=True)
            # Get the extent of the raster
            # xmin, ymin = affine * (0, 0)
            # xmax, ymax = affine * (dem.width, dem.height)
            xmin, ymin, xmax, ymax = dem.bounds
            # plot raster with coordinates
            im = plt.imshow(array, cmap=cmap, extent=[xmin, xmax, ymin, ymax]) 
            # dem.nodatavals
    else:
        im = data
    # plot to check correspondencies.. comment if not individual cases
    
    # add a colorbar with a label
    borders.plot(facecolor="none", edgecolor="black", linewidth=1.5, ax=ax)
    
    # show the plot
    plt.title(title)
    fig.colorbar(im, cmap='jet', ax=ax, label=colorbar)     
    

def vecrasplot(vectordata, rasterdata, **plt_kwargs):#title = 'CountryPlot', colorbar = 'values', cmap='jet'):
    """plot a raster with a vector layer over.
    vectordata = a shapefile or geopackage file with vector data (lines, polygons or points)
    rasterdata = raster in .tif or similar format
    
    cmap = default 'jet' """
    
    vector = gpd.read_file(vectordata)
    geom = vector.geometry
        
    fig,ax=plt.subplots()
    
    if rasterdata is not None:
        with rasterio.open(rasterdata) as dem:
            affine = dem.transform
            array = dem.read(1, out_dtype='float32', masked=True)
            # Get the extent of the raster
            # xmin, ymin = affine * (0, 0)
            # xmax, ymax = affine * (dem.width, dem.height)
            xmin, ymin, xmax, ymax = dem.bounds
            # plot raster with coordinates
            im = plt.imshow(array, extent=[xmin, xmax, ymin, ymax], **plt_kwargs) 
            # dem.nodatavals
    else:
        im = rasterdata
        
    # add a colorbar with a label
    geom.plot(facecolor="none", edgecolor="black", linewidth=1.5, ax=ax)
    
    # show the plot
    # plt.title(title)
    fig.colorbar(im, ax=ax) #, cmap='jet', label=colorbar)