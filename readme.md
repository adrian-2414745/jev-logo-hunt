Challenge: Find the logo in the wall image.
Solution with Jev


1. slices the images in 20 crops with an overlap
2. rescale slices to upper limit
3. ask Jev in 2 calls (logo as the only state, slices as criteria/instructions):   
    3.1 box for each slice slice: the logo in this image that matches `logo`  
    3.2 noul for each slice: does `logo` appear in this image  
4. select the top 2 slices by noul probability + box confidence
5. ask Jev a criteria: which slice contains logo?
6. select winner from best choice

Approach and strategy by human, code by AI

