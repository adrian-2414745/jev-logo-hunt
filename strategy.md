1. slice the image in 10 vertical (top-down) overlapping slices
2. send 1st jev request as a `choice`

state: {
    "wall": <wall.png>
    questions: {
        type: slice
        instructions: which slice contains <logo.png>
        criteria: {
            slice1: <slice1.png>
            ...
            slice10: <slice1.png>
        }
    }
}

3. select slice with highest probabilities answer
  "probabilities": {
        "slice1": 1.0,
        "slice2": 0.2,
        "slice3": 0.0
      }

4. send 2nd jev request as a `box`
  "state": {
        "slice": <selected-slice.png>
         "logo": <logo.png>
        },
  "questions": {
    
      "assets": {"6e1d0b7c-kitchen": {"type": "image", "part": "kitchen-photo"}},
      "find-box-logo": {"type": "box", "instructions": "the logo  in `photo` who matches `logo`"}
    }

responds 
     "answers": {
    "find-box-log": {
      "type": "box",
      "box": {
        "top": 0.25,
        "bottom": 0.82,
        "left": 0.44,
        "right": 0.84
      },
      "confidence": 0.92
    }

box: The four edges, top, bottom, left, and right, each from 0 to 1. left is less than right, and top is less than bottom.

Reading a Box
To draw the box or crop to it, multiply each edge by the image’s width or height in pixels:

from PIL import Image

image = Image.open("kitchen.jpg")
width, height = image.size
mug = response["answers"]["mug"]
edges = mug["box"]

box = (
    round(edges["left"] * width),
    round(edges["top"] * height),
    round(edges["right"] * width),
    round(edges["bottom"] * height),
)
image.crop(box).save("mug.jpg")


how to include images
```
curl https://jevmodel.org/v1/systemone \
  -H "Authorization: Bearer $JEVMODEL_API_KEY" \
  -H "TypeSafe-Danger-Zone-Images: true" \
  -F 'request={
     "model": "jev-1.14.0",
    "state": {"photo": "6e1d0b7c-kitchen"},
    "assets": {"6e1d0b7c-kitchen": {"type": "image", "part": "kitchen-photo"}},
    "questions": {
      "mug": {"type": "box", "instructions": "the coffee mug in `photo`"}
    }
  };type=application/json' \
  -F 'kitchen-photo=@kitchen.jpg;type=image/jpeg'
  ```

  print each http response body and code

  using the box response coordinages draw a border around the wall.png (make sure to track and offset coordiantes from the slice - script does this) and save it as `answer.png` (delete or overwrite any existing answer.png)

  read API from here https://api.typesafe.ai/openapi.json
  but use endpoint https://jevmodel.org/v1/systemone