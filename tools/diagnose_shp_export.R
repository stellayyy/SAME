suppressPackageStartupMessages(library(sf))
config <- jsonlite::fromJSON('docs/real-data-verification/diagnosis/z-dimension-input.json')
p <- st_read(config$data_path,quiet=TRUE)
folder <- 'docs/real-data-verification/diagnosis/shp-export-control-native-locale'
dir.create(folder,recursive=TRUE,showWarnings=FALSE)
check <- function(x,name,options=character()) tryCatch({path<-file.path(folder,paste0(name,'.shp'));st_write(x,path,quiet=TRUE,append=FALSE,layer_options=options);list(ok=TRUE,rows=nrow(st_read(path,quiet=TRUE)))},error=function(e) list(ok=FALSE,error=conditionMessage(e)))
r <- list(classes=lapply(st_drop_geometry(p),class),geometry=class(st_geometry(p)[[1]]),original=check(p,'original'),explicit_z=check(p,'explicit_z','SHPT=POLYGONZ'),xy=check(st_zm(p,drop=TRUE,what='ZM'),'xy'))
jsonlite::write_json(r,file.path(folder,'result.json'),auto_unbox=TRUE,pretty=TRUE)
print(r[c('geometry','original','explicit_z','xy')])

print(warnings())
