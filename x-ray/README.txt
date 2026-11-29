Put your chest X-ray pictures here, one folder per class (any capitalisation):
  x-ray/Normal/...        normal pictures
  x-ray/Tuberculosis/...  TB pictures
Then run:  bash run_all.sh
With a model already in model/xray/ the app starts straight away; the pictures are only used to build xray_ref.json
(picture-quality check) and, with RETRAIN=1, to train a new model.
